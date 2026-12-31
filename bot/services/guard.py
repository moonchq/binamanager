"""Обработка сообщения в управляемой группе: доверенные → антифлуд → подписка → мат и 18+.

Администраторы и состав бота свободны от антифлуда, но подписку проверяют у всех,
кроме доверенных (их добавляют вручную)."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .punishments import PunishmentEngine
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .journal import Journal

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

from .. import keyboards, texts
from ..models import Group, Resource
from ..repository import Repository
from ..telegram_gateway import Gateway
from .antiflood import FloodTracker
from .cache import TTLCache
from .captcha import CaptchaService, Issue
from .content import mat_word, nsfw_reason
from .permissions import Permissions, missing_group_rights
from .subscription import SubscriptionService

log = logging.getLogger(__name__)

# Частота уведомлений (секунды).
USER_NOTICE_COOLDOWN = 120  # одному пользователю в одной группе
GROUP_NOTICE_COOLDOWN = 10  # в группу вообще (защита от волны уведомлений)
ALERT_COOLDOWN = 3600  # предупреждения администратору о правах/доступе
STICKER_TTL = 86400  # название набора стикеров помним сутки


@dataclass
class Incoming:
    group_id: int
    group_title: str
    user_id: int
    user_name: str
    message_id: int
    media_group_id: str | None = None
    # Для антимата и 18+: текст или подпись, имя канала, откуда переслали, набор стикеров.
    text: str = ""
    sticker_set: str | None = None
    # Для проверки картинок и видео на 18+ (OpenAI Moderation).
    file_id: str | None = None
    file_unique_id: str | None = None
    media_kind: str | None = None  # image | video
    media_mime: str = "image/jpeg"
    media_duration: int | None = None
    # Превью — если видео/анимацию не удалось скачать или декодировать.
    thumb_file_id: str | None = None
    thumb_unique_id: str | None = None


class Verdict(str, Enum):
    UNMANAGED = "unmanaged"
    EXEMPT = "exempt"
    OK = "ok"
    BLOCKED_SUB = "blocked_sub"
    CAPTCHA = "captcha"
    RESTRICTED = "restricted"  # подозрительный: сообщение удалено, ждём CAPTCHA
    MUTED = "muted"
    BLOCKED_MAT = "blocked_mat"
    BLOCKED_NSFW = "blocked_nsfw"


class GroupGuard:
    def __init__(
        self,
        repo: Repository,
        gw: Gateway,
        subs: SubscriptionService,
        perms: Permissions,
        flood: FloodTracker,
        captcha: CaptchaService,
        vision=None,
        clock: Callable[[], float] = time.time,
        mono: Callable[[], float] = time.monotonic,
    ) -> None:
        self.repo = repo
        self.gw = gw
        self.subs = subs
        self.perms = perms
        self.flood = flood
        self.captcha = captcha
        self.vision = vision  # services.vision.VisionModerator | None
        self._clock = clock
        self._cooldowns: TTLCache[bool] = TTLCache(clock=mono)
        self._sticker_titles: TTLCache[str] = TTLCache(max_size=20_000, clock=mono)
        subs.on_resource_error = self._resource_error
        self.journal: Journal | None = None  # services.journal.Journal, подключается в AppContext
        self.punishments: PunishmentEngine | None = None  # services.punishments.PunishmentEngine

    # ---------- главное ----------
    async def handle(self, m: Incoming) -> Verdict:
        group = await self.repo.get_group(m.group_id)
        if group is None:
            return Verdict.UNMANAGED
        if await self.repo.is_trusted(m.group_id, m.user_id):
            return Verdict.EXEMPT
        staff = await self._staff(m.group_id, m.user_id)

        if group.flood_enabled and not staff:
            verdict = await self._antiflood(group, m)
            if verdict is not None:
                return verdict

        if group.sub_enabled:
            missing = await self.subs.missing_resources(m.group_id, m.user_id)
            if missing:
                await self._delete(group, m)
                await self.repo.mark_sub_block(m.group_id, m.user_id)
                await self._sub_notice(group, m, missing)
                return Verdict.BLOCKED_SUB
            # Был подписан — пауза уведомления сбрасывается: если отпишется,
            # бот снова попросит подписаться, а не удалит молча.
            self._cooldowns.pop(("sub", m.group_id, m.user_id))

        if not staff and (group.mat_enabled or group.nsfw_enabled):
            verdict = await self._content(group, m)
            if verdict is not None:
                return verdict
        return Verdict.OK

    async def _staff(self, group_id: int, user_id: int) -> bool:
        """Администраторы Telegram и состав модерации бота: без антифлуда, но с подпиской."""
        if (await self.repo.get_rank(group_id, user_id) or 0) > 0:
            return True
        return await self.perms.is_admin(group_id, user_id)

    # ---------- антифлуд ----------
    async def _antiflood(self, group: Group, m: Incoming) -> Verdict | None:
        count = self.flood.hit(m.group_id, m.user_id, self._clock(), group.flood_window, m.media_group_id)
        state = await self.repo.get_flood_state(m.group_id, m.user_id)

        if state == "suspicious":
            await self._delete(group, m)
            if count >= group.mute_threshold:
                setting = await self.repo.get_punishment_setting(group.chat_id, "flood")
                if self.punishments is not None and setting is not None and setting.enabled:
                    # Владелец настроил наказания за спам — применяем их лестницу.
                    result = await self.punishments.apply(
                        group,
                        m.user_id,
                        m.user_name,
                        m.message_id,
                        "flood",
                        texts.GUARD_REASON_FLOOD_CONT,
                        protect=False,
                        delete=False,
                        already_deleted=True,
                    )
                    self.flood.reset(m.group_id, m.user_id)
                    return Verdict.MUTED if (result.muted or result.banned) else Verdict.RESTRICTED
                await self._mute(group, m)
                return Verdict.MUTED
            # Пока не пройдена CAPTCHA — сообщения удаляются. Если прошлая
            # проверка истекла, выдаём новую (лимит внутри CaptchaService).
            await self._prompt_captcha(group, m)
            return Verdict.RESTRICTED

        if count >= group.captcha_threshold:
            await self.repo.set_flood_state(m.group_id, m.user_id, "suspicious")
            await self.repo.add_punishment(
                m.group_id, m.user_id, "captcha", f"{count} сообщ. за {group.flood_window} с"
            )
            await self._delete(group, m)
            await self._prompt_captcha(group, m)
            log.info("Флуд: %s в %s (%s сообщ.) → CAPTCHA", m.user_id, m.group_id, count)
            return Verdict.CAPTCHA
        return None

    async def _prompt_captcha(self, group: Group, m: Incoming) -> None:
        result = await self.captcha.issue(m.group_id, m.user_id, group.title)
        if result is Issue.NEED_START and self._cooldown(("cap", m.group_id, m.user_id), USER_NOTICE_COOLDOWN):
            # Писать в личку нельзя — предлагаем открыть чат с ботом.
            # Саму CAPTCHA в группе не показываем.
            await self.gw.send_message(
                m.group_id,
                texts.captcha_need_start(m.user_id, m.user_name),
                keyboards.start_link(self.gw.bot_username, f"cap_{m.group_id}"),
            )

    async def _mute(self, group: Group, m: Incoming) -> None:
        duration = group.mute_minutes * 60
        until = int(self._clock()) + duration
        ok = await self.gw.restrict(m.group_id, m.user_id, until)
        self.flood.reset(m.group_id, m.user_id)
        if not ok:
            await self._rights_alert(group)
            return
        await self.repo.add_punishment(m.group_id, m.user_id, "mute", texts.GUARD_REASON_FLOOD_CONT, duration)
        await self.repo.add_mute(m.group_id, m.user_id, m.user_name, until, texts.GUARD_REASON_FLOOD)
        log.info("Мут: %s в %s на %s мин", m.user_id, m.group_id, group.mute_minutes)
        if self.journal is not None:
            await self.journal.write(
                group.chat_id, texts.log_flood_mute(group.title, m.user_id, m.user_name, group.mute_minutes)
            )

    async def captcha_solved(self, group_id: int, user_id: int) -> None:
        await self.repo.set_flood_state(group_id, user_id, "normal")
        self.flood.reset(group_id, user_id)

    async def check_edit(self, m: Incoming) -> Verdict | None:
        """Отредактированное сообщение: только мат и 18+ (подписку и антифлуд правка не трогает)."""
        group = await self.repo.get_group(m.group_id)
        if group is None or not (group.mat_enabled or group.nsfw_enabled):
            return None
        if await self.repo.is_trusted(m.group_id, m.user_id) or await self._staff(m.group_id, m.user_id):
            return None
        return await self._content(group, m)

    # ---------- мат и 18+ ----------
    async def _content(self, group: Group, m: Incoming) -> Verdict | None:
        if group.nsfw_enabled:
            reason = nsfw_reason(m.text) or await self._nsfw_sticker(m.sticker_set)
            if not reason and self.vision is not None and m.file_id and m.media_kind:
                data = await self.gw.download_file(m.file_id)
                checked = None
                if data:
                    checked = await self.vision.nsfw(
                        m.file_unique_id or m.file_id, data, m.media_kind, m.media_mime, m.media_duration
                    )
                if checked is None and m.thumb_file_id:
                    thumb = await self.gw.download_file(m.thumb_file_id)
                    if thumb:
                        checked = await self.vision.nsfw(
                            m.thumb_unique_id or m.thumb_file_id, thumb, "image", "image/webp"
                        )
                if checked:
                    reason = texts.GUARD_REASON_IMAGE if m.media_kind == "image" else texts.GUARD_REASON_VIDEO
            if reason:
                await self._block(group, m, "nsfw", reason)
                return Verdict.BLOCKED_NSFW
        if group.mat_enabled:
            word = mat_word(m.text)
            if word:
                await self._block(group, m, "mat", word)
                return Verdict.BLOCKED_MAT
        return None

    async def _nsfw_sticker(self, name: str | None) -> str | None:
        if not name:
            return None
        title = self._sticker_titles.get(name)
        if title is None:
            title = await self.gw.sticker_set_title(name) or ""
            self._sticker_titles.set(name, title, STICKER_TTL)
        reason = nsfw_reason(f"{name.replace('_', ' ')} {title}")
        return f"{texts.GUARD_REASON_STICKER} «{title or name}»: {reason}" if reason else None

    async def _block(self, group: Group, m: Incoming, kind: str, reason: str) -> None:
        if self.punishments is not None:
            # Универсальная система наказаний: удаление, предупреждение, мут или бан
            # по настройкам владельца. Удаление по умолчанию (совместимо с прежним поведением).
            await self.punishments.apply(group, m.user_id, m.user_name, m.message_id, kind, reason, protect=False)
        else:
            await self._delete(group, m)
            await self.repo.add_punishment(m.group_id, m.user_id, kind, reason[:200])
        log.info("%s: сообщение %s в %s обработано", kind, m.user_id, m.group_id)
        if self._cooldown((kind, m.group_id, m.user_id), USER_NOTICE_COOLDOWN) and self._cooldown(
            (kind + "g", m.group_id), GROUP_NOTICE_COOLDOWN
        ):
            await self.gw.send_message(m.group_id, texts.content_notice(kind, m.user_id, m.user_name))
        if self.journal is not None and self.punishments is None:
            await self.journal.write(
                group.chat_id, texts.log_content(kind, group.title, m.user_id, m.user_name, reason)
            )

    # ---------- подписка ----------
    async def _sub_notice(self, group: Group, m: Incoming, missing: list[Resource]) -> None:
        if not self._cooldown(("sub", m.group_id, m.user_id), USER_NOTICE_COOLDOWN):
            return
        if not self._cooldown(("subg", m.group_id), GROUP_NOTICE_COOLDOWN):
            return
        await self.gw.send_message(
            m.group_id,
            texts.sub_notice(
                m.user_id, m.user_name, missing, f"https://t.me/{self.gw.bot_username}?start=sub_{m.group_id}"
            ),
            keyboards.resources(missing, check=True),
        )

    # ---------- служебное ----------
    async def _delete(self, group: Group, m: Incoming) -> None:
        if not await self.gw.delete_message(m.group_id, m.message_id):
            await self._rights_alert(group)

    async def _rights_alert(self, group: Group) -> None:
        if not self._cooldown(("rights", group.chat_id), ALERT_COOLDOWN):
            return
        need = missing_group_rights(await self.perms.bot_rights(group.chat_id))
        if need:
            await self.gw.send_message(group.chat_id, texts.rights_alert(group.title, need))

    async def _resource_error(self, group_id: int, res: Resource, error: str) -> None:
        if not self._cooldown(("res", group_id, res.chat_id), ALERT_COOLDOWN):
            return
        group = await self.repo.get_group(group_id)
        title = group.title if group else str(group_id)
        # Пишем тому админу, кто добавил ресурс, — только если он запускал бота.
        if await self.repo.has_started(res.added_by):
            await self.gw.send_message(res.added_by, texts.resource_alert(title, res, error))

    def _cooldown(self, key: tuple, seconds: int) -> bool:
        """True — можно действовать (и ставит паузу), False — ещё рано."""
        if self._cooldowns.get(key):
            return False
        self._cooldowns.set(key, True, seconds)
        return True
