"""Возврат покупки по номеру luna_tx. Без --confirm только проверка."""

import argparse
import asyncio
from uuid import uuid4

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.utils.token import TokenValidationError
from sqlalchemy.exc import SQLAlchemyError

from bot.config import load_config
from bot.database import create_engine, make_sessionmaker
from bot.models import LunaTx, StarOrder
from bot.repository import Repository
from bot.services.luna import make_payload
from bot.services.secretbox import build_cipher


class RefundError(Exception):
    pass


async def legacy_order(bot: Bot, tx: LunaTx) -> StarOrder:
    offset = 0
    while True:
        page = (await bot.get_star_transactions(offset=offset, limit=100)).transactions
        if not page:
            raise RefundError("Платёж у этого бота не найден.")
        for item in page:
            if item.id != tx.external_id:
                continue
            src = item.source
            if (
                not src
                or src.type != "user"
                or src.user.id != tx.user_id
                or src.transaction_type != "invoice_payment"
                or item.amount <= 0
                or (src.invoice_payload and src.invoice_payload != make_payload(tx.user_id, tx.amount))
            ):
                raise RefundError("Возврат уже выполнен или данные платежа не совпали.")
            return StarOrder(
                id=uuid4().hex,
                product="legacy_luna",
                status="paid",
                charge_id=item.id,
                source_bot_id=bot.id,
                receiver_bot_id=bot.id,
                user_id=tx.user_id,
                amount=tx.amount,
                stars=item.amount,
                created_at=tx.created_at,
            )
        offset += len(page)


async def refund(repo: Repository, bot: Bot, tx: LunaTx, confirm: bool) -> None:
    if not tx.external_id:
        raise RefundError("Нет идентификатора оплаты.")
    order = await repo.order_by_charge(tx.external_id)
    if not order:
        order = await legacy_order(bot, tx)
        if confirm:
            await repo.save_star_order(order)
    if (order.receiver_bot_id, order.user_id, order.amount) != (bot.id, tx.user_id, tx.amount):
        raise RefundError("Получатель или данные покупки не совпадают.")
    print(f"Бот {bot.id}, {order.amount} Luna, {order.stars} XTR, статус {order.status}")
    if not confirm or order.status == "refunded":
        return
    if order.status == "refunding":
        # После обрыва связи подтверждаем результат по исходящей операции Telegram.
        offset = 0
        while True:
            page = (await bot.get_star_transactions(offset=offset, limit=100)).transactions
            if not page:
                raise RefundError("Возврат не подтверждён. Резерв сохранён до сверки.")
            if any(row.id == tx.external_id and row.receiver is not None for row in page):
                await repo.finish_refund(order.id, True)
                return
            offset += len(page)
    await repo.hold_refund(order)
    try:
        if not await bot.refund_star_payment(user_id=tx.user_id, telegram_payment_charge_id=tx.external_id):
            raise RefundError("Возврат не подтверждён. Повторите сверку.")
    except TelegramBadRequest as exc:
        if "CHARGE_ALREADY_REFUNDED" not in exc.message.upper():
            await repo.finish_refund(order.id, False)
            raise
    await repo.finish_refund(order.id, True)
    print("Возврат выполнен.")


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tx", type=int)
    parser.add_argument("--legacy-bot-id", type=int)
    parser.add_argument("--confirm", action="store_true")
    args = parser.parse_args()
    cfg = load_config()
    engine = await create_engine(cfg.database_url)
    try:
        repo = Repository(make_sessionmaker(engine))
        tx = await repo.purchase_by_id(args.tx)
        if not tx or not tx.external_id:
            raise RefundError("Нет такой покупки.")
        order = await repo.order_by_charge(tx.external_id)
        receiver = order.receiver_bot_id if order else args.legacy_bot_id
        if not receiver:
            raise RefundError("Для старой покупки укажите --legacy-bot-id.")
        token = cfg.bot_token
        if receiver != int(token.split(":")[0]):
            if order and order.product != "legacy_luna":
                raise RefundError("Проверьте конфигурацию основного бота.")
            row = await repo.get_personal_bot_by_telegram_id(receiver)
            if not row:
                raise RefundError("Нет доступа к прежнему боту.")
            cipher = build_cipher()
            token = cipher.decrypt(row.encrypted_token)
            if not cipher.verify_fingerprint(token, row.bot_token_hash):
                raise RefundError("Ошибка проверки ключа.")
        async with Bot(token) as bot:
            if bot.id != receiver:
                raise RefundError("Неверный бот.")
            await refund(repo, bot, tx, args.confirm)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except RefundError as exc:
        raise SystemExit(str(exc)) from None
    except (RuntimeError, ValueError, OSError, SQLAlchemyError, TelegramAPIError, TokenValidationError) as exc:
        raise SystemExit(
            f"Операция не подтверждена ({type(exc).__name__}). Проверьте статус заказа и баланс Luna."
        ) from None
