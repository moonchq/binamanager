"""Один получатель XTR на весь процесс. Уведомления доставляет бот-витрина."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Callable
from uuid import uuid4

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, LabeledPrice, PreCheckoutQuery, SuccessfulPayment
from sqlalchemy.exc import SQLAlchemyError

from .. import keyboards, texts
from ..models import StarOrder
from ..repository import Repository
from . import luna

log = logging.getLogger(__name__)
_ID = re.compile("[0-9a-f]{32}")


class StarPayments:
    def __init__(self, repo: Repository, primary: Bot, lookup: Callable[[int], Bot | None] | None = None):
        self.repo = repo
        self._primary = primary
        self._lookup = lookup

    async def invoice(self, source: Bot, buyer: int, amount: int, stars: int) -> None:
        if luna.price_for(amount) != (amount, stars):
            raise ValueError("Цена изменилась")
        order = StarOrder(
            id=uuid4().hex,
            source_bot_id=source.id,
            receiver_bot_id=self._primary.id,
            user_id=buyer,
            product="luna",
            amount=amount,
            stars=stars,
            status="open",
            created_at=self.repo.now(),
        )
        await self.repo.save_star_order(order)
        balance = await self.repo.luna_balance(buyer)
        description = texts.luna_invoice_description(amount, stars)
        url = await self._primary.create_invoice_link(
            title=texts.luna_invoice_title(amount),
            description=description,
            payload=order.id,
            currency="XTR",
            provider_token="",
            prices=[LabeledPrice(label=f"{amount} Luna", amount=stars)],
        )
        markup = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=f"Оплатить {stars} ⭐", url=url)]])
        await source.send_message(
            buyer, f"{description}\nБаланс {balance} → {balance + amount} Luna.", reply_markup=markup
        )

    async def checkout(self, receiver: Bot, query: PreCheckoutQuery) -> bool:
        if receiver.id != self._primary.id or query.currency != "XTR" or not _ID.fullmatch(query.invoice_payload):
            return False
        return await self.repo.authorize_checkout(
            query.invoice_payload, receiver.id, query.from_user.id, query.total_amount, query.id
        )

    async def settle(self, receiver: Bot, buyer: int, payment: SuccessfulPayment) -> None:
        payload = payment.invoice_payload
        charge = payment.telegram_payment_charge_id
        if payment.currency != "XTR" or not charge:
            return
        if _ID.fullmatch(payload):
            if receiver.id != self._primary.id:
                return
            order = await self.repo.star_order(payload)
            if (
                not order
                or order.user_id != buyer
                or order.receiver_bot_id != receiver.id
                or order.product != "luna"
                or order.stars != payment.total_amount
            ):
                log.warning("event=stars_rejected reason=mismatch")
                return
            if order.status != "checkout":
                if order.charge_id != charge:
                    log.error("event=stars_rejected reason=unexpected_charge order=%s", order.id)
                return
        else:
            # Завершаем старые, уже одобренные до обновления платежи у прежнего получателя.
            legacy = luna.parse_payload(payload)
            if not legacy or legacy[1] != buyer or luna.price_for(legacy[0]) != (legacy[0], payment.total_amount):
                return
            order = StarOrder(
                id=uuid4().hex,
                source_bot_id=receiver.id,
                receiver_bot_id=receiver.id,
                user_id=buyer,
                product="legacy_luna",
                amount=legacy[0],
                stars=payment.total_amount,
                created_at=self.repo.now(),
            )
        credited = await self.repo.luna_credit(
            buyer,
            order.amount,
            "purchase",
            reason=texts.luna_payment_reason(order.stars),
            external_id=charge,
            order=order,
        )
        if credited:
            log.info("event=stars_credited order=%s", order.id)
            await self.notify(order.id, receiver)

    async def notify(self, order_id: str, receiver: Bot | None = None) -> None:
        order = await self.repo.claim_receipt(order_id)
        if not order:
            return
        source = self._primary if order.source_bot_id == self._primary.id else receiver
        if not source or source.id != order.source_bot_id:
            source = self._lookup(order.source_bot_id) if self._lookup else None
        if not source or source.id != order.source_bot_id:
            return
        try:
            balance = await self.repo.luna_balance(order.user_id)
            await source.send_message(
                order.user_id,
                texts.luna_paid(order.amount, balance),
                reply_markup=keyboards.luna_menu(),
                parse_mode="HTML",
            )
        except (TelegramAPIError, OSError) as exc:
            log.warning("event=stars_receipt_pending order=%s error=%s", order.id, type(exc).__name__)
            return
        await self.repo.receipt_sent(order.id)

    async def retry_receipts(self) -> None:
        while True:
            try:
                for order_id in await self.repo.due_receipts():
                    await self.notify(order_id)
            except (SQLAlchemyError, OSError) as exc:
                log.error("event=stars_receipt_retry error=%s", type(exc).__name__)
            await asyncio.sleep(30)
