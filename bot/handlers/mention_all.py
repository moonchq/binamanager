"""«/all», «алл», «@all», «все сюда» — упомянуть всех, кто писал в группе.

Telegram не даёт ботам список участников, поэтому бот зовёт тех, кто писал
при нём за последние 30 дней (не больше MAX_PEOPLE, недавние первыми).
Упоминания — по CHUNK в сообщении. Право — «all» (по умолчанию администратор,
меняется командой «доступ все 1»). Не чаще раза в PAUSE на группу."""

from __future__ import annotations

import logging

from aiogram import Router
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.filters import Filter
from aiogram.types import Message

from .. import texts
from ..context import AppContext
from ..rich import mention
from ..services.cache import TTLCache
from ..services.ranks import TITLES, Rank
from .common import owns_group
from .moderation import _journal, _name, _tell

log = logging.getLogger(__name__)
router = Router(name="mention_all")

WORDS = frozenset({"all", "алл", "олл", "@all", "@алл", "@все", "@everyone", "everyone"})
PHRASES = ("все сюда", "всем сюда")
CHUNK = 5
MAX_PEOPLE = 50
DAYS = 30
PAUSE = 300
_paused: TTLCache[int] = TTLCache(max_size=10_000)


def _parse(text: str | None, bot_username: str) -> str | None:
    """Текст после команды ('' — без текста) или None — это не /all."""
    if not text:
        return None
    t = text.strip()
    low = t.lower()
    for p in PHRASES:
        if low == p or low.startswith(p + " ") or low.startswith(p + "\n") or low.startswith(p + "!"):
            return t[len(p):].lstrip(" !\n")
    parts = t.split(maxsplit=1)
    head = parts[0].lower()
    if head[:1] in "/!.":
        head = head[1:]
    if not head.startswith("@"):  # «/all@binaupbot» — команда другому боту не нам
        head, _, at = head.partition("@")
        if at and at != bot_username.lower():
            return None
    if head not in WORDS:
        return None
    return parts[1].strip() if len(parts) > 1 else ""


class AllFilter(Filter):
    async def __call__(self, message: Message, app: AppContext) -> bool | dict:
        if message.chat.type not in ("group", "supergroup") or message.from_user is None:
            return False
        if message.sender_chat is not None or message.from_user.is_bot:
            return False
        rest = _parse(message.text, app.bot_username)
        return False if rest is None else {"rest": rest}


@router.message(AllFilter())
async def mention_all(message: Message, app: AppContext, rest: str) -> None:
    chat_id, actor = message.chat.id, message.from_user
    group = await app.repo.get_group(chat_id)
    if group is None or not owns_group(app, group):
        raise SkipHandler()
    rank = await app.ranks.of(chat_id, actor.id, fresh=True)
    need = await app.ranks.required(chat_id, "all")
    if rank < need:
        if rank == Rank.NONE:
            raise SkipHandler()  # обычное сообщение
        await _tell(app, message, texts.mod_rank_low(TITLES[need]))
        return
    now = app.repo.now()
    until = _paused.get(chat_id)
    if until is not None and until > now:
        await _tell(app, message, texts.all_wait(max(1, (until - now + 59) // 60)))
        return
    people = [(uid, name) for uid, name in await app.repo.recent_members(chat_id, now - DAYS * 86400,
                                                                         MAX_PEOPLE + 1)
              if uid != actor.id][:MAX_PEOPLE]
    if not people:
        await _tell(app, message, texts.ALL_NOBODY)
        return
    _paused.set(chat_id, now + PAUSE, PAUSE)
    marks = [mention(uid, name) for uid, name in people]
    who = mention(actor.id, _name(actor))
    await app.gw.send_message(chat_id, texts.all_call(who, rest, marks[:CHUNK]))
    for i in range(CHUNK, len(marks), CHUNK):
        await app.gw.send_message(chat_id, ", ".join(marks[i:i + CHUNK]))
    await _journal(app, message, "all", None, f"Позвано: {len(people)}", f"Текст: {rest}" if rest else "")
    log.info("/all в %s от %s: %s человек", chat_id, actor.id, len(people))
