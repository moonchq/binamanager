"""CAPTCHA в личных сообщениях.

Защита от повторного использования и подбора:
* у каждой CAPTCHA случайный id (secrets), он же в callback_data;
* ответ принимается только от того, кому выдана, и только один раз —
  перевод pending -> solved/failed атомарный (UPDATE ... WHERE status='pending');
* срок жизни ограничен, просроченные не принимаются;
* после неверного ответа выдаётся новая задача (старые кнопки мертвы);
* не больше MAX_PER_HOUR CAPTCHA в час на пользователя в группе — перебор
  6 вариантов ответа не окупается."""

from __future__ import annotations

import logging
import secrets
import time
from enum import Enum
from typing import Callable

from .. import texts
from ..models import Captcha
from ..repository import Repository
from ..telegram_gateway import Gateway
from .. import keyboards, texts

log = logging.getLogger(__name__)

TTL = 600
MAX_PER_HOUR = 5
OPTIONS = 6


class Issue(str, Enum):
    SENT = "sent"
    ALREADY = "already"  # действующая CAPTCHA уже отправлена
    NEED_START = "need_start"  # пользователь не запускал бота — писать ему нельзя
    LIMIT = "limit"


class Answer(str, Enum):
    SOLVED = "solved"
    WRONG = "wrong"
    EXPIRED = "expired"
    USED = "used"
    FOREIGN = "foreign"


class CaptchaService:
    def __init__(self, repo: Repository, gw: Gateway, clock: Callable[[], float] = time.time) -> None:
        self.repo = repo
        self.gw = gw
        self._clock = clock
        self._rng = secrets.SystemRandom()

    def _now(self) -> int:
        return int(self._clock())

    async def issue(self, group_id: int, user_id: int, group_title: str, force: bool = False) -> Issue:
        if not await self.repo.has_started(user_id):
            return Issue.NEED_START
        if not force and await self.repo.pending_captcha(group_id, user_id):
            return Issue.ALREADY
        if await self.repo.count_captchas_since(group_id, user_id, self._now() - 3600) >= MAX_PER_HOUR:
            return Issue.LIMIT
        captcha = self._generate(group_id, user_id)
        await self.repo.create_captcha(captcha)
        msg_id = await self.gw.send_message(
            user_id,
            texts.captcha(group_title, captcha.question),
            keyboards.captcha(captcha.id, captcha.options.split(",")),
        )
        if msg_id is None:
            # Бот заблокирован пользователем — больше не пишем ему.
            await self.repo.finish_captcha(captcha.id, "expired")
            await self.repo.forget_started(user_id)
            return Issue.NEED_START
        return Issue.SENT

    async def answer(self, captcha_id: str, user_id: int, option: int) -> tuple[Answer, Captcha | None]:
        captcha = await self.repo.get_captcha(captcha_id)
        if captcha is None:
            return Answer.USED, None
        if captcha.user_id != user_id:
            return Answer.FOREIGN, captcha
        if captcha.status != "pending":
            return Answer.USED, captcha
        if captcha.expires_at <= self._now():
            await self.repo.finish_captcha(captcha.id, "expired")
            return Answer.EXPIRED, captcha
        if option == captcha.answer_idx:
            if not await self.repo.finish_captcha(captcha.id, "solved"):
                return Answer.USED, captcha  # двойное нажатие
            return Answer.SOLVED, captcha
        if not await self.repo.finish_captcha(captcha.id, "failed"):
            return Answer.USED, captcha
        await self.repo.add_punishment(captcha.group_id, user_id, "captcha_failed", texts.CAPTCHA_FAIL_REASON)
        return Answer.WRONG, captcha

    def _generate(self, group_id: int, user_id: int) -> Captcha:
        a, b = self._rng.randint(2, 9), self._rng.randint(2, 9)
        correct = a + b
        values = {correct}
        while len(values) < OPTIONS:
            values.add(self._rng.randint(4, 18))
        options = list(values)
        self._rng.shuffle(options)
        now = self._now()
        return Captcha(
            id=secrets.token_urlsafe(12),
            group_id=group_id,
            user_id=user_id,
            question=f"{a} + {b}",
            options=",".join(map(str, options)),
            answer_idx=options.index(correct),
            status="pending",
            created_at=now,
            expires_at=now + TTL,
        )
