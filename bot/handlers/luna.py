"""Luna: баланс, покупка за Telegram Stars и история.

Оплата — только Telegram Stars (XTR). Зачисление идёт по successful_payment,
повторный платёж с тем же charge_id не зачисляется.
"""

from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message, PreCheckoutQuery
from sqlalchemy.exc import SQLAlchemyError

from .. import keyboards as kb
from .. import texts
from ..context import AppContext
from ..services import luna

log = logging.getLogger(__name__)
router = Router(name="luna")


class LunaInput(StatesGroup):
    custom = State()


async def _luna_home(cb: CallbackQuery, app: AppContext) -> None:
    if cb.message is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    balance = await app.repo.luna_balance(cb.from_user.id)
    await app.gw.edit_message(cb.message.chat.id, cb.message.message_id, texts.luna_home(balance), kb.luna_menu())


@router.callback_query(F.data.startswith("luna:"))
async def luna_callback(cb: CallbackQuery, app: AppContext, bot: Bot, state: FSMContext) -> None:
    if cb.data is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    if cb.message is None or cb.message.chat.type != "private":
        await cb.answer(texts.LUNA_PRIVATE_ONLY, show_alert=True)
        return
    parts = cb.data.split(":")
    action = parts[1] if len(parts) > 1 else ""
    uid = cb.from_user.id
    await state.clear()

    if action == "home":
        await _luna_home(cb, app)
    elif action == "buy":
        packs = luna.packs()
        await app.gw.edit_message(
            cb.message.chat.id, cb.message.message_id, texts.luna_buy(packs), kb.luna_packs(packs)
        )
    elif action == "custom":
        await state.set_state(LunaInput.custom)
        await app.gw.edit_message(
            cb.message.chat.id, cb.message.message_id, texts.luna_custom_prompt(), kb.luna_custom_back()
        )
    elif action == "history":
        page = int(parts[2]) if len(parts) == 3 and parts[2].isdigit() and len(parts[2]) < 6 else 0
        rows = await app.repo.luna_history(uid, 11, offset=page * 10)
        markup = kb.luna_back()
        arrows = []
        if page:
            arrows.append(kb._btn("‹", callback_data=f"luna:history:{page - 1}"))
        if len(rows) > 10:
            arrows.append(kb._btn("›", callback_data=f"luna:history:{page + 1}"))
        if arrows:
            markup.inline_keyboard.insert(0, arrows)
        await app.gw.edit_message(cb.message.chat.id, cb.message.message_id, texts.luna_history(rows[:10]), markup)
    elif action == "pay" and len(parts) == 3:
        try:
            amount = int(parts[2])
        except ValueError:
            await cb.answer(texts.LUNA_INVALID, show_alert=True)
            return
        pack = luna.find_pack(amount)
        if pack is None:
            await cb.answer(texts.LUNA_INVALID, show_alert=True)
            return
        amount, stars = pack
        key = ("invoice", uid, cb.message.message_id, amount)
        if app.confirmations.get(key):
            await cb.answer("Счёт уже запрошен.")
            return
        app.confirmations.set(key, "sent", 15)
        try:
            if app.stars is None:
                raise RuntimeError("Платежи не настроены")
            await app.stars.invoice(bot, uid, amount, stars)
        except (TelegramAPIError, SQLAlchemyError, OSError, ValueError, RuntimeError) as exc:
            app.confirmations.pop(key)
            log.error("event=invoice_failed error_code=%s", type(exc).__name__)
            await cb.answer(texts.LUNA_PAY_FAILED, show_alert=True)
            return
        await cb.answer(texts.LUNA_INVOICE_SENT)
        return
    else:
        await cb.answer(texts.LUNA_STALE_BUTTON, show_alert=True)
        return
    await cb.answer()


@router.message(LunaInput.custom, F.chat.type == "private", F.text)
async def luna_custom_amount(message: Message, app: AppContext, state: FSMContext, bot: Bot) -> None:
    if message.from_user is None:
        return
    text = (message.text or "").strip().replace(" ", "").replace("_", "")
    if text.lower() in ("отмена", "назад", "cancel", "/cancel"):
        await state.clear()
        await app.gw.send_message(
            message.chat.id,
            texts.luna_home(await app.repo.luna_balance(message.from_user.id)),
            kb.luna_menu(),
        )
        return
    if not text.isascii() or not text.isdecimal() or len(text) > 9:
        await app.tidy.transient(message.chat.id, texts.LUNA_CUSTOM_FORMAT, delay=8)
        return
    amount = int(text)
    if luna.find_pack(amount) is not None:
        await app.tidy.transient(message.chat.id, texts.LUNA_CUSTOM_PACK, delay=8)
        return
    stars = luna.custom_stars(amount)
    if stars is None:
        await app.tidy.transient(message.chat.id, texts.LUNA_CUSTOM_FORMAT, delay=8)
        return
    await state.clear()
    uid = message.from_user.id
    key = ("invoice", uid, "custom", amount)
    if app.confirmations.get(key):
        await app.tidy.transient(message.chat.id, "Счёт уже запрошен.", delay=8)
        return
    app.confirmations.set(key, "sent", 15)
    try:
        if app.stars is None:
            raise RuntimeError("Платежи не настроены")
        await app.stars.invoice(bot, uid, amount, stars)
    except (TelegramAPIError, SQLAlchemyError, OSError, ValueError, RuntimeError) as exc:
        app.confirmations.pop(key)
        log.error("event=invoice_failed error_code=%s", type(exc).__name__)
        await app.tidy.transient(message.chat.id, texts.LUNA_PAY_FAILED, delay=8)
        return


@router.pre_checkout_query()
async def pre_checkout(query: PreCheckoutQuery, app: AppContext, bot: Bot) -> None:
    ok = False
    try:
        async with asyncio.timeout(5):
            if app.stars:
                ok = await app.stars.checkout(bot, query)
    except (TimeoutError, SQLAlchemyError, OSError) as exc:
        log.warning("event=stars_checkout_failed error=%s", type(exc).__name__)
    try:
        async with asyncio.timeout(4):
            await query.answer(ok=ok, error_message=None if ok else "Счёт недоступен. Создайте новый в разделе Luna.")
    except (TimeoutError, TelegramAPIError, OSError) as exc:
        log.warning("event=stars_checkout_answer_failed error=%s", type(exc).__name__)


@router.message(F.successful_payment)
async def paid(message: Message, app: AppContext, bot: Bot) -> None:
    if app.stars and message.from_user and message.successful_payment:
        await app.stars.settle(bot, message.from_user.id, message.successful_payment)
