"""Luna: покупка за Telegram Stars, история и защита от двойного зачисления."""

from __future__ import annotations

import datetime as dt

from aiogram import Bot
from aiogram.methods import (
    AnswerCallbackQuery,
    AnswerPreCheckoutQuery,
    CreateInvoiceLink,
    EditMessageText,
    SendInvoice,
    SendMessage,
    SendRichMessage,
)
from aiogram.types import Chat, Message, PreCheckoutQuery, SuccessfulPayment, Update, User

from bot.services import luna
from bot.services.stars import StarPayments

from . import test_e2e
from .test_buttons import _cb
from .test_e2e import GROUP, USER

world = test_e2e.world


def _datas(markup) -> list[str]:
    return [b.callback_data for row in markup.inline_keyboard for b in row]


def _edited(method: EditMessageText) -> str:
    return method.text or (method.rich_message.html if method.rich_message else "")


def _checkout(user_id: int, payload: str, amount: int = 50) -> dict:
    return {
        "pre_checkout_query": PreCheckoutQuery(
            id="pc-1",
            from_user=User(id=user_id, is_bot=False, first_name="u"),
            currency="XTR",
            total_amount=amount,
            invoice_payload=payload,
        )
    }


def _payment(user_id: int, payload: str, charge: str, amount: int = 50) -> dict:
    return {
        "message": Message(
            message_id=801,
            date=dt.datetime.now(),
            chat=Chat(id=user_id, type="private"),
            from_user=User(id=user_id, is_bot=False, first_name="u"),
            successful_payment=SuccessfulPayment(
                currency="XTR",
                total_amount=amount,
                invoice_payload=payload,
                telegram_payment_charge_id=charge,
                provider_payment_charge_id="prov-1",
            ),
        )
    }


async def test_profile_has_no_economy_buttons_but_buy_opens_luna(world):
    session, _app, feed, message = world
    await feed(message(USER, USER, "/me"))
    profile = session.of(SendRichMessage)[-1]
    assert "luna:home" not in _datas(profile.reply_markup)
    assert _datas(profile.reply_markup) == ["home:show"]
    await feed(message(USER, USER, "Купить Luna"))
    store = session.of(SendRichMessage)[-1]
    luna_datas = [b.callback_data for row in store.reply_markup.inline_keyboard for b in row]
    assert "luna:buy" in luna_datas
    assert "me:profile" not in luna_datas


async def test_luna_home_and_history_are_private(world):
    session, _app, feed, _message = world
    await feed(_cb(USER, "luna:home"))
    assert "Баланс" in _edited(session.of(EditMessageText)[-1])
    await feed(_cb(USER, "luna:history"))
    assert "Пока пусто" in _edited(session.of(EditMessageText)[-1])


async def test_luna_home_in_group_is_denied(world):
    session, _app, feed, _message = world
    await feed(_cb(USER, "luna:home", chat_id=GROUP, chat_type="supergroup"))
    answers = session.of(AnswerCallbackQuery)
    assert answers and answers[-1].show_alert and "в личке" in answers[-1].text


async def test_luna_pay_opens_stars_invoice(world):
    session, _app, feed, _message = world
    await feed(_cb(USER, "luna:pay:100"))
    invoice = session.of(CreateInvoiceLink)[-1]
    assert invoice.currency == "XTR"
    assert invoice.provider_token == ""
    assert not session.of(SendInvoice)
    assert len(invoice.payload.encode()) == 32
    link = session.of(SendMessage)[-1]
    assert link.chat_id == USER and link.reply_markup.inline_keyboard[0][0].url == "https://t.me/$test_invoice"
    assert [(p.label, p.amount) for p in invoice.prices] == [("100 Luna", 50)]


async def test_luna_unknown_pack_is_rejected(world):
    session, _app, feed, _message = world
    await feed(_cb(USER, "luna:pay:999999"))
    assert session.of(CreateInvoiceLink) == []
    assert session.of(AnswerCallbackQuery)[-1].show_alert


async def test_checkout_validated(world):
    session, _app, feed, _message = world
    await feed(_checkout(USER, luna.make_payload(USER, 100)))
    assert not session.of(AnswerPreCheckoutQuery)[-1].ok
    await feed(_cb(USER, "luna:pay:100"))
    payload = session.of(CreateInvoiceLink)[-1].payload
    await feed(_checkout(USER, payload))
    assert session.of(AnswerPreCheckoutQuery)[-1].ok is True
    await feed(_checkout(USER + 1, payload))
    assert session.of(AnswerPreCheckoutQuery)[-1].ok is False
    await feed(_checkout(USER, "other:100"))
    assert session.of(AnswerPreCheckoutQuery)[-1].ok is False


async def test_payment_credits_once(world):
    session, app, feed, _message = world
    payload = luna.make_payload(USER, 100)
    await feed(_payment(USER, payload, "charge-1"))
    assert await app.repo.luna_balance(USER) == 100
    # Повторное событие с тем же charge_id не зачисляет второй раз.
    await feed(_payment(USER, payload, "charge-1"))
    assert await app.repo.luna_balance(USER) == 100

    await feed(_cb(USER, "luna:history"))
    history = _edited(session.of(EditMessageText)[-1])
    assert "Покупка" in history and "+100" in history


async def test_payment_with_foreign_payload_is_ignored(world):
    _session, app, feed, _message = world
    await feed(_payment(USER + 1, luna.make_payload(USER, 100), "charge-2"))
    assert await app.repo.luna_balance(USER) == 0
    assert await app.repo.luna_balance(USER + 1) == 0


async def test_payment_rejects_wrong_price_or_currency(world):
    session, app, feed, _ = world
    await feed(_cb(USER, "luna:pay:100"))
    payload = session.of(CreateInvoiceLink)[-1].payload
    for amount, currency in ((49, "XTR"), (51, "XTR"), (50, "USD")):
        checkout = _checkout(USER, payload, amount)
        checkout["pre_checkout_query"] = checkout["pre_checkout_query"].model_copy(update={"currency": currency})
        await feed(checkout)
        assert not session.of(AnswerPreCheckoutQuery)[-1].ok
        payment = _payment(USER, payload, "invalid", amount)
        payment["message"] = payment["message"].model_copy(
            update={
                "successful_payment": payment["message"].successful_payment.model_copy(update={"currency": currency})
            }
        )
        await feed(payment)
        assert await app.repo.luna_balance(USER) == 0


async def test_custom_amount_invoice_and_payment(world):
    session, app, feed, message = world
    await feed(_cb(USER, "luna:buy"))
    buy = session.of(EditMessageText)[-1]
    assert "luna:custom" in _datas(buy.reply_markup)
    assert "210 Luna" in _edited(buy) and "100 Stars (−5%)" in _edited(buy)
    pay_rows = [
        [b.text for b in row]
        for row in buy.reply_markup.inline_keyboard
        if all(b.callback_data and b.callback_data.startswith("luna:pay:") for b in row)
    ]
    assert pay_rows == [["50 Stars", "100 Stars"], ["225 Stars", "400 Stars"]]

    await feed(_cb(USER, "luna:custom"))
    assert "2 Luna = 1 Star" in _edited(session.of(EditMessageText)[-1])
    await feed(message(USER, USER, "300"))
    invoice = session.of(CreateInvoiceLink)[-1]
    assert invoice.prices[0].label == "300 Luna"
    assert invoice.prices[0].amount == 150
    assert (await app.repo.star_order(invoice.payload)).amount == 300

    await feed(_checkout(USER, invoice.payload, amount=150))
    assert session.of(AnswerPreCheckoutQuery)[-1].ok is True
    await feed(_payment(USER, invoice.payload, "custom-charge", amount=150))
    assert await app.repo.luna_balance(USER) == 300

    # По цене пакета свою сумму оплатить нельзя.
    await feed(_checkout(USER, invoice.payload, amount=50))
    assert session.of(AnswerPreCheckoutQuery)[-1].ok is False


async def test_custom_amount_requires_even_number_and_not_pack(world):
    session, _app, feed, message = world
    await feed(_cb(USER, "luna:custom"))
    await feed(message(USER, USER, "301"))
    assert session.of(CreateInvoiceLink) == []
    await feed(message(USER, USER, "500"))
    assert session.of(CreateInvoiceLink) == []
    await feed(message(USER, USER, "400"))
    assert session.of(CreateInvoiceLink)[-1].prices[0].amount == 200


async def test_personal_shop_main_receiver(world):
    main, app, feed, message = world
    shop = test_e2e.FakeSession()
    source = Bot("654321:TEST", session=shop)
    primary = Bot("123456:TEST", session=main)
    app.stars = StarPayments(app.repo, primary, lambda uid: source if uid == source.id else None)

    async def personal(update):
        await test_e2e.DP.feed_update(source, Update(update_id=120 + len(shop.calls), **update), app=app)

    await personal(_cb(USER, "luna:pay:100"))
    payload = main.of(CreateInvoiceLink)[-1].payload
    order = await app.repo.star_order(payload)
    assert (order.source_bot_id, order.receiver_bot_id, order.user_id, order.product, order.amount, order.stars) == (
        source.id,
        primary.id,
        USER,
        "luna",
        100,
        50,
    )
    assert shop.of(SendMessage)[-1].reply_markup.inline_keyboard[0][0].url == "https://t.me/$test_invoice"
    await personal(_checkout(USER, payload))
    assert not shop.of(AnswerPreCheckoutQuery)[-1].ok
    await feed(_checkout(USER + 1, payload))
    assert not main.of(AnswerPreCheckoutQuery)[-1].ok
    await feed(_checkout(USER, payload))
    assert main.of(AnswerPreCheckoutQuery)[-1].ok
    await personal(_payment(USER, payload, "bad"))
    await feed(_payment(USER + 1, payload, "bad"))
    await feed(_payment(USER, payload, "bad", 51))
    assert await app.repo.luna_balance(USER) == await app.repo.luna_balance(USER + 1) == 0
    for charge in ("paid", "paid", "unexpected"):
        await feed(_payment(USER, payload, charge))
    assert await app.repo.luna_balance(USER) == 100
    assert len(shop.of(SendMessage)) == 2 and not main.of(SendMessage)
    assert (await app.repo.star_order(payload)).charge_id == "paid"
    await feed(_checkout(USER, payload))
    assert not main.of(AnswerPreCheckoutQuery)[-1].ok
    await personal(_cb(USER, "luna:custom"))
    await personal(message(USER, USER, "300"))
    assert main.of(CreateInvoiceLink)[-1].prices[0].amount == 150
    assert not shop.of(CreateInvoiceLink) and not shop.of(SendInvoice)
    other = main.of(CreateInvoiceLink)[-1].payload
    await feed(_checkout(USER, other, 150))
    await feed(_payment(USER, other, "paid", 150))
    assert await app.repo.luna_balance(USER) == 100


async def test_refund_uses_receiver_once(world):
    from unittest.mock import AsyncMock, Mock

    import pytest

    from tools.refund_stars import RefundError, refund

    main, app, feed, _ = world
    await feed(_cb(USER, "luna:pay:100"))
    payload = main.of(CreateInvoiceLink)[-1].payload
    await feed(_checkout(USER, payload))
    await feed(_payment(USER, payload, "refund-charge"))
    tx = (await app.repo.luna_history(USER))[0]
    bot = Mock(id=123456, refund_star_payment=AsyncMock(return_value=True))
    with pytest.raises(RefundError):
        await refund(app.repo, Mock(id=654321), tx, True)
    await refund(app.repo, bot, tx, False)
    assert await app.repo.luna_balance(USER) == 100
    bot.refund_star_payment.assert_not_awaited()
    await refund(app.repo, bot, tx, True)
    await refund(app.repo, bot, tx, True)
    bot.refund_star_payment.assert_awaited_once_with(user_id=USER, telegram_payment_charge_id="refund-charge")
    assert await app.repo.luna_balance(USER) == 0
    assert (await app.repo.star_order(payload)).status == "refunded"


async def test_legacy_refund_proves_receiver(world):
    from unittest.mock import AsyncMock, Mock

    import pytest

    from tools.refund_stars import RefundError, refund

    _, app, _, _ = world
    await app.repo.luna_credit(USER, 100, "purchase", external_id="old")
    tx = (await app.repo.luna_history(USER))[0]
    bot = Mock(
        id=654321,
        refund_star_payment=AsyncMock(return_value=True),
        get_star_transactions=AsyncMock(return_value=Mock(transactions=[])),
    )
    with pytest.raises(RefundError):
        await refund(app.repo, bot, tx, True)
    bot.refund_star_payment.assert_not_awaited()
    src = Mock(
        user=Mock(id=USER),
        transaction_type="invoice_payment",
        type="user",
        invoice_payload=luna.make_payload(USER, 100),
    )
    bot.get_star_transactions.return_value = Mock(transactions=[Mock(id="old", amount=50, source=src)])
    await refund(app.repo, bot, tx, True)
    assert (await app.repo.order_by_charge("old")).receiver_bot_id == 654321
    bot.refund_star_payment.assert_awaited_once_with(user_id=USER, telegram_payment_charge_id="old")


async def test_receipt_retried_after_shop_restart(world, monkeypatch):
    main, app, feed, _ = world
    shop = test_e2e.FakeSession()
    primary = Bot("123456:TEST", session=main)
    source = Bot("654321:TEST", session=shop)
    app.stars = StarPayments(app.repo, primary)
    await app.stars.invoice(source, USER, 100, 50)
    invoice = main.of(CreateInvoiceLink)[-1]
    assert "Баланс" not in invoice.description
    await feed(_checkout(USER, invoice.payload))
    await feed(_payment(USER, invoice.payload, "offline"))
    assert await app.repo.luna_balance(USER) == 100
    assert len(shop.of(SendMessage)) == 1 and not main.of(SendMessage)
    now = app.repo.now()
    monkeypatch.setattr(app.repo, "now", lambda: now + 121)
    restored = StarPayments(app.repo, primary, lambda _: source)
    assert await app.repo.due_receipts() == [invoice.payload]
    await restored.notify(invoice.payload)
    await restored.notify(invoice.payload)
    assert len(shop.of(SendMessage)) == 2 and not await app.repo.due_receipts()


async def test_checkout_expired_or_failed(world, monkeypatch):
    from unittest.mock import AsyncMock

    main, app, feed, _ = world
    await feed(_cb(USER, "luna:pay:100"))
    payload = main.of(CreateInvoiceLink)[-1].payload
    now = app.repo.now()
    monkeypatch.setattr(app.repo, "now", lambda: now + 86401)
    await feed(_checkout(USER, payload))
    assert not main.of(AnswerPreCheckoutQuery)[-1].ok
    monkeypatch.setattr(app.repo, "authorize_checkout", AsyncMock(side_effect=TimeoutError))
    await feed(_checkout(USER, payload))
    assert not main.of(AnswerPreCheckoutQuery)[-1].ok
    assert (await app.repo.star_order(payload)).status == "open"
