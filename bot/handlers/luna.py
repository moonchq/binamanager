"""Luna: баланс, покупка за Telegram Stars и история.

Оплата — только Telegram Stars (XTR). Зачисление идёт по successful_payment,
повторный платёж с тем же charge_id не зачисляется.
"""

from __future__ import annotations

import logging

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.types import CallbackQuery, LabeledPrice, Message, PreCheckoutQuery

from .. import keyboards as kb
from .. import texts
from ..context import AppContext
from ..services import luna

log = logging.getLogger(__name__)
router = Router(name="luna")


async def _luna_home(cb: CallbackQuery, app: AppContext) -> None:
    if cb.message is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    balance = await app.repo.luna_balance(cb.from_user.id)
    await app.gw.edit_message(cb.message.chat.id, cb.message.message_id, texts.luna_home(balance), kb.luna_menu())


@router.callback_query(F.data.startswith("luna:"))
async def luna_callback(cb: CallbackQuery, app: AppContext, bot: Bot) -> None:
    if cb.data is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    if cb.message is None or cb.message.chat.type != "private":
        await cb.answer(texts.LUNA_PRIVATE_ONLY, show_alert=True)
        return
    parts = cb.data.split(":")
    action = parts[1] if len(parts) > 1 else ""
    uid = cb.from_user.id

    if action == "home":
        await _luna_home(cb, app)
    elif action == "buy":
        packs = luna.packs()
        await app.gw.edit_message(
            cb.message.chat.id, cb.message.message_id, texts.luna_buy(packs), kb.luna_packs(packs)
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
        balance = await app.repo.luna_balance(uid)
        try:
            await bot.send_invoice(
                chat_id=cb.message.chat.id,
                title=texts.luna_invoice_title(amount),
                description=texts.luna_invoice_description(amount, stars)
                + f" Баланс {balance} → {balance + amount} Luna.",
                payload=luna.make_payload(uid, amount),
                provider_token="",
                currency="XTR",
                prices=[LabeledPrice(label=f"{amount} Luna", amount=stars)],
            )
        except (TelegramAPIError, OSError, ValueError, RuntimeError) as exc:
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


@router.pre_checkout_query()
async def pre_checkout(query: PreCheckoutQuery) -> None:
    parsed = luna.parse_payload(query.invoice_payload)
    if parsed is None or query.currency != "XTR" or luna.find_pack(parsed[0]) != (parsed[0], query.total_amount):
        await query.answer(ok=False, error_message=texts.LUNA_INVALID)
        return
    if parsed[1] != query.from_user.id:
        await query.answer(ok=False, error_message=texts.LUNA_INVALID)
        return
    await query.answer(ok=True)


@router.message(F.successful_payment)
async def paid(message: Message, app: AppContext) -> None:
    payment = message.successful_payment
    if payment is None or message.from_user is None:
        return
    parsed = luna.parse_payload(payment.invoice_payload)
    if parsed is None:
        log.warning("Чужой платёж без payload Luna")
        return
    amount, user_id = parsed
    if (
        user_id != message.from_user.id
        or payment.currency != "XTR"
        or not payment.telegram_payment_charge_id
        or luna.find_pack(amount) != (amount, payment.total_amount)
    ):
        log.warning("Платёж Luna не прошёл сверку")
        return
    credited = await app.repo.luna_credit(
        user_id,
        amount,
        "purchase",
        reason=texts.luna_payment_reason(payment.total_amount),
        external_id=payment.telegram_payment_charge_id or None,
    )
    balance = await app.repo.luna_balance(user_id)
    text = texts.luna_paid(amount, balance) if credited else texts.luna_duplicate(amount, balance)
    await app.gw.send_message(user_id, text, kb.luna_menu() if credited else None)
    log.info("event=luna_payment result=%s", "credited" if credited else "duplicate")
