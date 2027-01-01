"""Команды группы и подтверждение чистки участников."""

from __future__ import annotations

import secrets

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.types import CallbackQuery, Message

from .. import keyboards as kb
from ..context import AppContext
from ..rich import esc
from ..services.moderation import parse_duration
from ..services.ranks import Ranks
from ..telegram_gateway import member_info_from
from .common import owns_group
from .moderation import _bot_allowed, _journal

router = Router(name="chat_management")
CLEANUP = {
    "kick_inactive": ("inactive", "Кик неактив", 7 * 86400, 86400, 366 * 86400, "2д"),
    "kick_active": ("active", "Кик актив", 60, 1, 600, "1м"),
    "kick_new": ("new", "Кик новичков", 3600, 1, 30 * 86400, "1ч"),
}
CHAT_COMMANDS = frozenset((*CLEANUP, "kick_deleted", "rules", "clear_rules", "pin", "unpin"))
BATCH_SIZE = 20


async def manage_chat(message: Message, app: AppContext, bot: Bot, name: str, tail: str) -> None:
    actor = message.from_user
    gid = message.chat.id
    group = await app.repo.get_group(gid)
    if not actor or actor.is_bot or message.sender_chat or not group or not owns_group(app, group):
        return
    if name == "rules" and not tail:
        if group.rules_text:
            await app.gw.send_message(gid, f"<b>Правила группы</b>\n\n{esc(group.rules_text)}")
        else:
            await app.gw.send_ephemeral(
                gid,
                actor.id,
                "Правила не заданы.",
                kb.start_link(app.bot_username, f"sub_{gid}", "Условия участия"),
            )
        return
    permission = "rules" if name == "clear_rules" else "kick_inactive" if name == "kick_deleted" else name
    if not await app.ranks.allowed(gid, actor.id, permission):
        await app.gw.send_ephemeral(gid, actor.id, "Недостаточно прав.")
        return
    if name == "kick_deleted":
        await app.gw.send_ephemeral(gid, actor.id, "Telegram Bot API не отмечает удалённые аккаунты.")
        return
    if name in ("rules", "clear_rules"):
        if (name == "clear_rules" and tail) or len(tail) > 3500:
            await app.gw.send_ephemeral(
                gid, actor.id, f"Формат · {'-правила' if name == 'clear_rules' else 'правила текст (до 3500 символов)'}"
            )
            return
        await app.repo.update_group(gid, rules_text=tail if name == "rules" else None)
        await app.gw.send_message(gid, "Правила сохранены." if name == "rules" else "Правила удалены.")
        return
    if name in ("pin", "unpin"):
        await _pin(message, app, bot, name, tail)
        return
    await _preview(message, app, name, tail)


async def _pin(message: Message, app: AppContext, bot: Bot, name: str, tail: str) -> None:
    gid = message.chat.id
    replied = message.reply_to_message
    mid: int | None
    if tail:
        if not (tail.isascii() and tail.isdecimal() and len(tail) <= 10 and 0 < int(tail) <= 2**31 - 1):
            await app.gw.send_message(gid, "Укажите ID сообщения или ответьте на него.")
            return
        mid = int(tail)
    else:
        mid = replied.message_id if replied else None
    if name == "pin" and not mid:
        await app.gw.send_message(gid, "Ответьте на сообщение или укажите его ID.")
        return
    try:
        if name == "pin" and mid:
            ok = await bot.pin_chat_message(gid, mid, disable_notification=True)
        else:
            ok = await bot.unpin_chat_message(gid, message_id=mid)
    except (TelegramAPIError, OSError):
        ok = False
    await app.gw.send_message(
        gid,
        ("Закреплено." if name == "pin" else "Откреплено.") if ok else "Проверьте сообщение и право бота на закреп.",
    )


async def _preview(message: Message, app: AppContext, name: str, tail: str) -> None:
    actor = message.from_user
    if not actor:
        return
    gid = message.chat.id
    if message.chat.type != "supergroup":
        await app.gw.send_ephemeral(gid, actor.id, "Чистка доступна в супергруппе.")
        return
    error = await _bot_allowed(app, gid, "restrict")
    if error:
        await app.gw.send_ephemeral(gid, actor.id, error)
        return
    mode, title, default, minimum, maximum, example = CLEANUP[name]
    limit = BATCH_SIZE
    tokens = tail.split()
    seconds: int | None
    if mode == "inactive" and len(tokens) == 1 and tail.isascii() and tail.isdecimal():
        if len(tail) > 2 or not 1 <= int(tail) <= BATCH_SIZE:
            await app.gw.send_ephemeral(gid, actor.id, f"Укажите число от 1 до {BATCH_SIZE} или срок.")
            return
        limit, seconds = int(tail), minimum
    else:
        seconds, consumed = parse_duration(tokens, bare_hours=False) if tokens else (default, 0)
        if seconds is None or consumed != len(tokens) or not minimum <= seconds <= maximum:
            await app.gw.send_ephemeral(gid, actor.id, f"Пример · {title} {example}")
            return

    cutoff = app.repo.now() - seconds
    protected = {actor.id, app.gw.bot_id, *await app.repo.trusted_ids(gid)}
    protected.update(row.user_id for row in await app.repo.list_ranks(gid))
    try:
        protected.update(admin.user_id for admin in await app.gw.list_admins(gid))
    except (TelegramAPIError, OSError):
        await app.gw.send_ephemeral(gid, actor.id, "Не удалось проверить администраторов.")
        return
    known = await app.repo.cleanup_candidates(gid, mode, cutoff, BATCH_SIZE * 3)
    candidates = [(uid, label) for uid, label in known if uid not in protected][:limit]
    if not candidates:
        await app.gw.send_ephemeral(gid, actor.id, "Среди известных боту участников совпадений нет.")
        return
    token = secrets.token_urlsafe(9)
    app.cleanup_plans.set(
        (gid, actor.id, token), (gid, actor.id, name, seconds, tuple(uid for uid, _ in candidates)), 90
    )
    names = "\n".join(f"• {esc(label[:64])} · {uid}" for uid, label in candidates)
    await app.gw.send_ephemeral(
        gid,
        actor.id,
        f"<b>{title} · {len(candidates)}</b>\n{names}",
        kb._kb(
            [
                [
                    kb._btn("Исключить", callback_data=f"cleanup:{token}:yes", style="danger"),
                    kb._btn("Отмена", callback_data=f"cleanup:{token}:no"),
                ]
            ]
        ),
    )


@router.callback_query(F.data.regexp(r"^cleanup:[A-Za-z0-9_-]{12}:(yes|no)$"))
async def confirm_cleanup(callback: CallbackQuery, app: AppContext, bot: Bot) -> None:
    if not callback.message or not callback.data:
        return
    _, token, choice = callback.data.split(":")
    gid, uid = callback.message.chat.id, callback.from_user.id
    key = (gid, uid, token)
    plan = app.cleanup_plans.get(key)
    if not plan:
        await callback.answer("Подтверждение истекло.", show_alert=True)
        return
    app.cleanup_plans.pop(key)
    if choice == "no":
        await callback.answer("Отменено.")
        await app.gw.edit_message(gid, callback.message.message_id, "Чистка отменена.")
        return
    _, _, name, seconds, targets = plan
    group = await app.repo.get_group(gid)
    sender = await app.perms.member(gid, uid, fresh=True)
    if (
        not group
        or not owns_group(app, group)
        or not sender
        or not sender.is_member
        or Ranks.resolve(sender, await app.repo.get_rank(gid, uid)) < await app.ranks.required(gid, name)
        or await _bot_allowed(app, gid, "restrict")
    ):
        await callback.answer("Недостаточно прав.", show_alert=True)
        return
    busy = ("cleanup_running", gid)
    if app.confirmations.get(busy):
        await callback.answer("Чистка уже идёт.")
        return
    app.confirmations.set(busy, token, 180)
    try:
        await callback.answer("Выполняю чистку.")
        mode = CLEANUP[name][0]
        cutoff = app.repo.now() - seconds
        removed = 0
        for target in targets:
            try:
                status = await bot.get_chat_member(gid, target)
                info = member_info_from(status)
                if status.user.is_bot or info.is_admin or not info.is_member:
                    continue
                if await app.repo.get_rank(gid, target) or target in await app.repo.trusted_ids(gid):
                    continue
                if not await app.repo.cleanup_candidates(gid, mode, cutoff, 1, (target,)):
                    continue
                # only_if_banned=False исключает текущего участника и оставляет возможность вернуться.
                if await bot.unban_chat_member(gid, target, only_if_banned=False):
                    await app.repo.forget_member(gid, target)
                    removed += 1
            except (TelegramAPIError, OSError):
                continue
        result = f"Исключено · {removed} из {len(targets)}"
        if not await app.gw.edit_message(gid, callback.message.message_id, result):
            await app.gw.send_ephemeral(gid, uid, result)
        if isinstance(callback.message, Message):
            await _journal(
                app, callback.message.model_copy(update={"from_user": callback.from_user}), "kick", None, result
            )
    finally:
        app.confirmations.pop(busy)
