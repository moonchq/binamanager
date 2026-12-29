"""Luna: баланс, покупка за Telegram Stars и история.

Оплата — только Telegram Stars (XTR). Зачисление идёт по successful_payment,
повторный платёж с тем же charge_id не зачисляется.
"""

from __future__ import annotations

import logging

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery, LabeledPrice, Message, PreCheckoutQuery

from .. import keyboards as kb
from .. import texts
from ..context import AppContext
from ..services import luna

log = logging.getLogger(__name__)
router = Router(name="luna")


async def _luna_home(cb: CallbackQuery, app: AppContext) -> None:
    balance = await app.repo.luna_balance(cb.from_user.id)
    await app.gw.edit_message(cb.message.chat.id, cb.message.message_id, texts.luna_home(balance), kb.luna_menu())


@router.callback_query(F.data.startswith("luna:"))
async def luna_callback(cb: CallbackQuery, app: AppContext, bot: Bot) -> None:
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
        await app.gw.edit_message(cb.message.chat.id, cb.message.message_id,
                                  texts.luna_buy(packs), kb.luna_packs(packs))
    elif action == "history":
        rows = await app.repo.luna_history(uid, 10)
        await app.gw.edit_message(cb.message.chat.id, cb.message.message_id,
                                  texts.luna_history(rows), kb.luna_back())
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
        try:
            await bot.send_invoice(
                chat_id=cb.message.chat.id,
                title=texts.luna_invoice_title(amount),
                description=texts.luna_invoice_description(amount, stars),
                payload=luna.make_payload(uid, amount),
                provider_token="",
                currency="XTR",
                prices=[LabeledPrice(label=f"{amount} Luna", amount=stars)],
            )
        except Exception:  # noqa: BLE001 — Telegram мог не включить Stars
            log.exception("Не удалось выставить счёт Luna %s для %s", amount, uid)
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
    if parsed is None or luna.find_pack(parsed[0]) is None:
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
        log.warning("Чужой платёж без payload Luna: %s", payment.invoice_payload)
        return
    amount, user_id = parsed
    if user_id != message.from_user.id or luna.find_pack(amount) is None:
        log.warning("Платёж Luna не совпал с пользователем: %s", payment.invoice_payload)
        return
    credited = await app.repo.luna_credit(
        user_id, amount, "purchase",
        reason=texts.luna_payment_reason(payment.total_amount),
        external_id=payment.telegram_payment_charge_id or None,
    )
    balance = await app.repo.luna_balance(user_id)
    text = texts.luna_paid(amount, balance) if credited else texts.luna_duplicate(amount, balance)
    await app.gw.send_message(message.chat.id, text, kb.luna_menu() if credited else None)
    log.info("Luna: %s %s для %s (charge %s)", "зачислено" if credited else "повтор",
             amount, user_id, payment.telegram_payment_charge_id)
