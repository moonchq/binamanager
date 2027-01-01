"""Запуск дуэли ответом и обработка кнопок игроков."""

from __future__ import annotations

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.types import CallbackQuery, Message

from ..context import AppContext
from ..duel_store import MAX_STAKE
from ..rich import send_html
from ..services.duels import duel_view
from ..texts import duel_score
from .common import owns_group

router = Router(name="duels")


async def start_duel(message: Message, app: AppContext, bot: Bot, tail: str) -> None:
    actor, gid = message.from_user, message.chat.id
    group = await app.repo.get_group(gid)
    if not actor or actor.is_bot or message.sender_chat or not group or not owns_group(app, group):
        return
    reply = message.reply_to_message
    target = reply.from_user if reply and not reply.sender_chat else None
    if not target:
        await app.gw.send_ephemeral(gid, actor.id, "Ответь на сообщение соперника")
        return
    if target.id == actor.id or target.is_bot:
        await app.gw.send_ephemeral(gid, actor.id, "Выбери другого участника")
        return
    stake = 0
    if tail:
        if not (tail.isascii() and tail.isdecimal() and len(tail) <= len(str(MAX_STAKE))):
            await app.gw.send_ephemeral(gid, actor.id, "Пример · дуэль 10")
            return
        stake = int(tail)
        if stake > MAX_STAKE:
            await app.gw.send_ephemeral(gid, actor.id, f"Максимальная ставка · {MAX_STAKE} Luna")
            return
        if await app.repo.luna_balance(actor.id) < stake:
            await app.gw.send_ephemeral(gid, actor.id, "Недостаточно Luna")
            return
    thread_id = message.message_thread_id if message.is_topic_message else None
    row = await app.repo.duels.create(
        gid, bot.id, (actor.id, actor.full_name), (target.id, target.full_name), stake, thread_id=thread_id
    )
    if not row:
        await app.gw.send_ephemeral(gid, actor.id, "Один из игроков уже в дуэли")
        return
    text, markup = duel_view(row, await app.duels.icons())
    try:
        sent = await send_html(bot, gid, text, markup, thread_id=thread_id)
    except (TelegramAPIError, OSError):
        await app.repo.duels.discard_unpublished(row.id)
        return
    await app.repo.duels.bind(row.id, sent.message_id)


@router.callback_query(F.data.regexp(r"^duel:[a-f0-9]{24}:[0-9]{1,10}:(accept|reject|spin|shoot|rematch)$"))
async def duel_action(callback: CallbackQuery, app: AppContext, bot: Bot) -> None:
    if not callback.message or not callback.data:
        return
    _, duel_id, revision, action = callback.data.split(":")
    gid = callback.message.chat.id
    group = await app.repo.get_group(gid)
    if callback.from_user.is_bot or not group or not owns_group(app, group):
        await callback.answer("Дуэль недоступна")
        return
    error = await app.repo.duels.move(
        duel_id,
        gid,
        bot.id,
        action=action,
        user_id=callback.from_user.id,
        revision=int(revision),
        message_id=callback.message.message_id,
    )
    await callback.answer(error)
    if not error:
        await app.duels.render(duel_id, bot)


async def duel_group_profile(message: Message, app: AppContext) -> None:
    actor, gid = message.from_user, message.chat.id
    group = await app.repo.get_group(gid)
    if not actor or actor.is_bot or message.sender_chat or not group or not owns_group(app, group):
        return
    stats = await app.repo.duels.stats(actor.id, gid)
    await app.gw.send_ephemeral(gid, actor.id, duel_score(stats, await app.duels.icons()))
