"""«доступ» — свои права группы: кто с какого ранга может пользоваться функцией.

  доступ             таблица: функция — с какого ранга
  доступ бан 5       бан и разбан — только владелец (5)
  доступ бан         одна строка
  доступ бан сброс   вернуть по умолчанию; доступ сброс — всё

Раньше команда была «пд» — убрана: в игровых чатах так пишут постоянно.

Ранги цифрой: 1 модератор, 2 администратор, 3 главный админ, 4 заместитель,
5 владелец. По умолчанию заместитель может всё, остальное — по серьёзности
(см. REQUIRED). Менять права — заместитель и владелец (само право «доступ» тоже
настраивается). Нельзя поставить ранг выше своего и тронуть то, что выше
своего ранга: заместитель не отнимет у владельца то, что тот закрыл на 5."""

from __future__ import annotations

import logging

from aiogram import Router
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.filters import Filter
from aiogram.types import Message

from .. import texts
from ..context import AppContext
from ..services.moderation import _LOOKUP
from ..services.ranks import (PERM_BY_WORD, PERM_NUMBERS, PERM_OF_ACTION, PERMS, TITLES, Rank, default_of,
                              dump_perms)
from .common import owns_group
from .moderation import _journal, _tell

log = logging.getLogger(__name__)
router = Router(name="perms")

WORDS = frozenset({"пк", "права", "доступ", "perms", "rights"})  # коротко — «пк», старые алиасы работают
RESET = frozenset({"сброс", "сбросить", "reset", "default", "по умолчанию"})


def _tokens(text: str | None, bot_username: str) -> list[str] | None:
    if not text:
        return None
    parts = text.strip().lower().replace("ё", "е").split()
    if not parts:
        return None
    head = parts[0].lstrip("/!.")
    head, _, at = head.partition("@")
    if at and at != bot_username.lower():
        return None
    return parts[1:] if head in WORDS else None


class PermsFilter(Filter):
    async def __call__(self, message: Message, app: AppContext) -> bool | dict:
        if message.chat.type not in ("group", "supergroup") or message.from_user is None:
            return False
        if message.sender_chat is not None:
            return False
        args = _tokens(message.text, app.bot_username)
        return False if args is None else {"args": args}


def _key_of(words: list[str]) -> str | None:
    phrase = " ".join(words)
    if phrase in PERM_BY_WORD:
        return PERM_BY_WORD[phrase]
    action = _LOOKUP.get(phrase)
    return PERM_OF_ACTION.get(action) if action else None


@router.message(PermsFilter())
async def perms_command(message: Message, app: AppContext, args: list[str]) -> None:
    chat_id, uid = message.chat.id, message.from_user.id
    group = await app.repo.get_group(chat_id)
    if group is None or not owns_group(app, group):
        raise SkipHandler()
    rank = await app.ranks.of(chat_id, uid, fresh=True)
    if rank == Rank.NONE:
        raise SkipHandler()  # обычное сообщение
    own = await app.ranks.overrides(chat_id)
    title = message.chat.title or group.title

    if not args:
        rows = [(name, own.get(key, default_of(key)), key in own) for key, (_, name, _) in PERMS.items()]
        await _tell(app, message, texts.perms_table(title, rows), info=True)
        return

    need = await app.ranks.required(chat_id, "perms")
    if " ".join(args) in RESET:
        if rank < need:
            await _tell(app, message, texts.mod_rank_low(TITLES[need]))
            return
        kept = {k: v for k, v in own.items() if max(v, default_of(k)) > rank}  # выше своего не трогаем
        await app.repo.update_group(chat_id, perms=dump_perms(kept))
        await app.gw.send_message(chat_id, texts.perms_reset(None))
        await _journal(app, message, "perms", None, "Все права сброшены по умолчанию")
        return

    if len(args) >= 2 and " ".join(args[-2:]) in RESET:  # «доступ бан по умолчанию»
        words, value = args[:-2], "сброс"
    elif args[-1] in PERM_NUMBERS or args[-1] in RESET:
        words, value = args[:-1], args[-1]
    else:  # «доступ бан» — только показать
        words, value = args, None
    key = _key_of(words)
    if key is None:
        await _tell(app, message, texts.PERMS_UNKNOWN)
        return
    name = PERMS[key][1]
    current = own.get(key, default_of(key))
    if value is None:
        await _tell(app, message, texts.perms_line(name, current, key in own), info=True)
        return
    if rank < need:
        await _tell(app, message, texts.mod_rank_low(TITLES[need]))
        return
    if current > rank:
        await _tell(app, message, texts.perms_locked(current))
        return
    if value in RESET:
        new = default_of(key)
        if new > rank:
            await _tell(app, message, texts.perms_locked(new))
            return
        own.pop(key, None)
        reply = texts.perms_reset(name, new)
    else:
        new = PERM_NUMBERS[value]
        if new > rank:
            await _tell(app, message, texts.PERMS_ABOVE_OWN)
            return
        if new == default_of(key):
            own.pop(key, None)
        else:
            own[key] = new
        reply = texts.perms_set(name, new)
    await app.repo.update_group(chat_id, perms=dump_perms(own))
    await app.gw.send_message(chat_id, reply)
    await _journal(app, message, "perms", None, f"{name}: {int(current)} → {int(new)}")
    log.info("Права %s в %s: %s -> %s (от %s)", key, chat_id, current, new, uid)
