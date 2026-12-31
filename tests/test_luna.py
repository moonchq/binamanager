"""Luna: покупка за Telegram Stars, история и защита от двойного зачисления."""

from __future__ import annotations

import datetime as dt

from aiogram.methods import AnswerCallbackQuery, AnswerPreCheckoutQuery, EditMessageText, SendInvoice, SendRichMessage
from aiogram.types import Chat, Message, PreCheckoutQuery, SuccessfulPayment, User

from bot.services import luna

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
    invoice = session.of(SendInvoice)[-1]
    assert invoice.currency == "XTR"
    assert invoice.provider_token == ""
    assert invoice.chat_id == USER
    assert invoice.payload == luna.make_payload(USER, 100)
    assert [(p.label, p.amount) for p in invoice.prices] == [("100 Luna", 50)]


async def test_luna_unknown_pack_is_rejected(world):
    session, _app, feed, _message = world
    await feed(_cb(USER, "luna:pay:999999"))
    assert session.of(SendInvoice) == []
    assert session.of(AnswerCallbackQuery)[-1].show_alert


async def test_checkout_validated(world):
    session, _app, feed, _message = world
    await feed(_checkout(USER, luna.make_payload(USER, 100)))
    assert session.of(AnswerPreCheckoutQuery)[-1].ok is True
    await feed(_checkout(USER + 1, luna.make_payload(USER, 100)))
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
    payload = luna.make_payload(USER, 100)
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
    invoice = session.of(SendInvoice)[-1]
    assert invoice.prices[0].label == "300 Luna"
    assert invoice.prices[0].amount == 150
    assert invoice.payload == luna.make_payload(USER, 300)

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
    assert session.of(SendInvoice) == []
    await feed(message(USER, USER, "500"))
    assert session.of(SendInvoice) == []
    await feed(message(USER, USER, "400"))
    assert session.of(SendInvoice)[-1].prices[0].amount == 200
