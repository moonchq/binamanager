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
import secrets

from aiogram import F, Router
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.filters import Filter
from aiogram.types import Message

from .. import keyboards as kb
from .. import texts
from ..commands import aliases_of, find
from ..context import AppContext
from ..services.moderation import _LOOKUP
from ..services.ranks import PERM_BY_WORD, PERM_NUMBERS, PERM_OF_ACTION, PERMS, TITLES, Rank, default_of, dump_perms
from .common import owns_group
from .moderation import _journal, _tell

log = logging.getLogger(__name__)
router = Router(name="perms")

WORDS = frozenset({"rights", *aliases_of("rights")})  # коротко — «пк», старые алиасы работают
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
    spec = find(phrase)
    action = spec.name if spec else _LOOKUP.get(phrase)
    return PERM_OF_ACTION.get(action) if action else None


async def permission_detail(message: Message, app: AppContext, words: list[str]) -> None:
    actor = message.from_user
    if not actor:
        return
    key = _key_of([word.casefold().replace("ё", "е") for word in words])
    if key is None:
        await app.gw.send_ephemeral(message.chat.id, actor.id, texts.PERMS_UNKNOWN)
        return
    overrides = await app.ranks.overrides(message.chat.id)
    title = PERMS[key][1]
    await app.gw.send_ephemeral(
        message.chat.id, actor.id, texts.perms_line(title, overrides.get(key, default_of(key)), key in overrides)
    )


@router.message(PermsFilter())
async def perms_command(message: Message, app: AppContext, args: list[str]) -> None:
    if message.from_user is None:
        return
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
        nonce = secrets.token_urlsafe(9)
        app.confirmations.set(("permissions", chat_id, uid, group.perms), nonce, 120)
        await app.tidy.transient(
            chat_id,
            "Сбросить доступные вам права команд к исходным значениям?",
            kb._kb(
                [
                    [
                        kb._btn("Сбросить права", callback_data=f"resetperm:{nonce}:yes", style="danger"),
                        kb._btn("Отмена", callback_data=f"resetperm:{nonce}:no"),
                    ]
                ]
            ),
            delay=120,
        )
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
    new = default_of(key) if value in RESET else PERM_NUMBERS[value]
    error = await set_permission(app, group, rank, own, key, new)
    if error:
        await _tell(app, message, error)
        return
    reply = texts.perms_reset(name, new) if value in RESET else texts.perms_set(name, new)
    await app.gw.send_message(chat_id, reply)
    await _journal(app, message, "perms", None, f"{name}: {int(current)} → {int(new)}")
    log.info("Права %s в %s: %s -> %s (от %s)", key, chat_id, current, new, uid)


async def set_permission(app, group, rank, own, key, new):
    need = await app.ranks.required(group.chat_id, "perms")
    if rank < need:
        return texts.mod_rank_low(TITLES[need])
    current = own.get(key, default_of(key))
    if current > rank:
        return texts.perms_locked(current)
    if new == Rank.NONE and default_of(key) != Rank.NONE:
        return "Эта команда требует ранг."
    if new > rank:
        return texts.PERMS_ABOVE_OWN
    if new == default_of(key):
        own.pop(key, None)
    else:
        own[key] = new
    if not await app.repo.replace_permissions(group, dump_perms(own)):
        return "Права изменились. Обновите экран."
    return None


@router.callback_query(F.data.regexp(r"^resetperm:[a-zA-Z0-9_-]+:(yes|no)$"))
async def reset_permissions(cb, app: AppContext):
    if not cb.message or cb.message.chat.type not in ("group", "supergroup"):
        await cb.answer()
        return
    gid, uid = cb.message.chat.id, cb.from_user.id
    _, nonce, action = cb.data.split(":")
    group = await app.repo.get_group(gid)
    rank = await app.ranks.of(gid, uid, fresh=True)
    if (
        not group
        or not owns_group(app, group)
        or rank < await app.ranks.required(gid, "perms")
        or not app.confirmations.consume(("permissions", gid, uid, group.perms), nonce)
    ):
        await cb.answer("Подтверждение недоступно.", show_alert=True)
        return
    if action == "yes":
        own = await app.ranks.overrides(gid)
        kept = {k: v for k, v in own.items() if max(v, default_of(k)) > rank}
        if not await app.repo.replace_permissions(group, dump_perms(kept)):
            await cb.answer("Права изменились. Повторите команду.", show_alert=True)
            return
        await _journal(
            app, cb.message.model_copy(update={"from_user": cb.from_user}), "perms", None, texts.PERMS_RESET_JOURNAL
        )
    await cb.answer()
    await app.gw.edit_message(gid, cb.message.message_id, texts.perms_reset(None) if action == "yes" else "Отменено.")


PERMISSION_SECTIONS = {
    "mod": ("Модерация", ("mute", "ban", "kick", "del", "warn", "amnesty", "kick_inactive", "kick_active", "kick_new")),
    "team": ("Участники и ранги", ("trust", "promote", "add")),
    "lists": ("Списки", ("mutelist", "banlist", "warnlist")),
    "group": (
        "Управление и призывы",
        ("all", "status", "settings", "perms", "pin", "rules", "marriage", "marriage_manage"),
    ),
}


async def permissions_view(cb, app, group, action):
    gid = group.chat_id
    uid = cb.from_user.id
    own = await app.ranks.overrides(gid)
    rank = await app.ranks.of(gid, uid, fresh=True)
    prefix = f"pa:{gid}:perm"
    parts = action.split(":")
    rows = []
    note = ""
    if len(parts) == 1:
        title = "Права команд"
        text = "Выберите раздел. Право действует на все алиасы команды."
        for section, (label, _) in PERMISSION_SECTIONS.items():
            rows.append([kb._btn(label, callback_data=f"{prefix}:section:{section}")])
        back = f"pa:{gid}:settings"
    elif len(parts) == 3 and parts[1] == "section" and parts[2] in PERMISSION_SECTIONS:
        title, keys = PERMISSION_SECTIONS[parts[2]]
        text = "Для каждой команды указан минимальный ранг."
        for k in keys:
            current = own.get(k, default_of(k))
            rows.append([kb._btn(f"{PERMS[k][1]} · {TITLES[current]}", callback_data=prefix + ":" + k)])
        back = prefix
    else:
        key = parts[1]
        if key not in PERMS:
            await cb.answer("Обновите экран.")
            return
        title = PERMS[key][1]
        current = own.get(key, default_of(key))
        if len(parts) > 2:
            if len(parts) != 4 or parts[2] != str(int(current)) or parts[3] not in PERM_NUMBERS:
                await cb.answer("Права изменились. Обновите экран.", show_alert=True)
                return
            new = PERM_NUMBERS[parts[3]]
            error = await set_permission(app, group, rank, own, key, new)
            if error:
                await cb.answer("Проверьте права и обновите экран.", show_alert=True)
                return
            note = f"{TITLES[current]} → {TITLES[new]}"
            await app.journal.write(gid, texts.log_entry("perms", group.title, [f"ID {uid}", f"{title} · {note}"]))
            current = new
        text = f"Минимальный ранг · {TITLES[current]}"
        if current <= rank and rank >= await app.ranks.required(gid, "perms"):
            for value in PERM_NUMBERS.values():
                if value <= rank and value != current and (value != Rank.NONE or default_of(key) == Rank.NONE):
                    rows.append([kb._btn(TITLES[value], callback_data=f"{prefix}:{key}:{int(current)}:{int(value)}")])
        else:
            text += "<br>Для вашего ранга доступен только просмотр."
        section = next(name for name, (_, keys) in PERMISSION_SECTIONS.items() if key in keys)
        back = f"{prefix}:section:{section}"
    rows.append([kb._btn("Назад", callback_data=back)])
    from ..rich import esc

    await app.gw.edit_message(
        uid, cb.message.message_id, f"<h4>{title} · {esc(group.title)}</h4><p>{text}</p>", kb._kb(rows)
    )
    await cb.answer(note or None)
