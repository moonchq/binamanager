import asyncio
import datetime as dt

from aiogram.methods import AnswerCallbackQuery, SendMessage
from aiogram.types import Chat, ChatMemberLeft, ChatMemberMember, ChatMemberUpdated, User

from . import test_e2e
from .test_buttons import _cb
from .test_e2e import ADMIN, GROUP, USER

world = test_e2e.world


async def test_marriage_consent_and_restoration(world, monkeypatch):
    session, app, feed, message = world
    partner, outsider = USER + 1, USER + 2
    for uid in (USER, partner, outsider):
        session.statuses[(GROUP, uid)] = "member"
    now = app.repo.now()
    monkeypatch.setattr(app.repo, "now", lambda: now)
    await feed(message(GROUP, USER, f"брак {partner}"))
    token = session.of(SendMessage)[-1].reply_markup.inline_keyboard[0][0].callback_data
    await feed(_cb(outsider, token, GROUP, "supergroup"))
    assert not await app.repo.marriage_of(GROUP, USER)
    await feed(_cb(partner, token, GROUP, "supergroup"))
    await feed(_cb(partner, token, GROUP, "supergroup"))
    first = await app.repo.marriage_of(GROUP, USER)
    assert first and first.second_id == partner
    assert (await app.repo.marriage_of(GROUP, partner)).id == first.id
    await feed(message(GROUP, USER, "топ браков"))
    assert "Топ браков" in session.of(SendMessage)[-1].text
    now += 86400 + 4 * 3600
    await feed(message(GROUP, USER, "топ пар"))
    assert "1 дн. 4 ч." in session.of(SendMessage)[-1].text
    await feed(message(GROUP, USER, "моя пара"))
    assert "В браке · 1 дн. 4 ч." in session.of(SendMessage)[-1].text
    await feed(message(GROUP, USER, f"брак участника {partner}"))
    assert "В браке · 1 дн. 4 ч." in session.of(SendMessage)[-1].text
    await feed(message(GROUP, USER, "развод"))
    token = session.of(SendMessage)[-1].reply_markup.inline_keyboard[0][0].callback_data
    await feed(_cb(USER, token, GROUP, "supergroup"))
    assert not await app.repo.marriage_of(GROUP, USER)
    now += 86400
    await feed(message(GROUP, partner, f"брак {USER}"))
    await feed(message(GROUP, USER, "Брак да"))
    restored = await app.repo.marriage_of(GROUP, USER)
    assert restored.id == first.id
    assert restored.started_at == first.started_at + 86400
    assert restored.expires_at == first.expires_at + 86400


async def test_marriage_permissions_and_paid_extension(world):
    session, app, feed, message = world
    partner = USER + 1
    for uid in (USER, partner):
        session.statuses[(GROUP, uid)] = "member"
    await feed(message(GROUP, ADMIN, "пк"))
    assert "Брак и развод — 0" in session.of(SendMessage)[-1].text
    await feed(message(GROUP, ADMIN, "пк брак 1"))
    await feed(message(GROUP, USER, f"брак {partner}"))
    assert "Недостаточно прав" in session.of(SendMessage)[-1].text
    await feed(message(GROUP, USER, "подробнее пк брак"))
    assert "модератор" in session.of(SendMessage)[-1].text.lower()
    await feed(message(GROUP, ADMIN, "пк брак 0"))
    await feed(message(GROUP, USER, f"брак {partner}"))
    await feed(message(GROUP, partner, "Брак да"))
    before = await app.repo.marriage_of(GROUP, USER)
    await app.repo.luna_credit(USER, 20, "test")
    await feed(message(GROUP, USER, "Продлить брак 3"))
    token = session.of(SendMessage)[-1].reply_markup.inline_keyboard[0][0].callback_data
    await feed(_cb(partner, token, GROUP, "supergroup"))
    assert await app.repo.luna_balance(USER) == 20
    await feed(_cb(USER, token, GROUP, "supergroup"))
    await feed(_cb(USER, token, GROUP, "supergroup"))
    assert await app.repo.luna_balance(USER) == 14
    assert (await app.repo.marriage_of(GROUP, USER)).expires_at == before.expires_at + 3 * 86400
    await feed(message(GROUP, USER, "Увеличить срок брака"))
    token = session.of(SendMessage)[-1].reply_markup.inline_keyboard[0][0].callback_data
    await feed(message(GROUP, ADMIN, "Брак цена продления 4"))
    assert session.of(SendMessage)[-1].text == "Продление · 12 ч. за 1 Luna."
    await feed(_cb(USER, token, GROUP, "supergroup"))
    assert await app.repo.luna_balance(USER) == 13
    assert (await app.repo.marriage_of(GROUP, USER)).expires_at == before.expires_at + 7 * 43200
    assert session.of(AnswerCallbackQuery)


async def test_marriage_admin_reset_and_leave(world):
    session, app, feed, message = world
    partner = USER + 1
    for uid in (USER, partner):
        session.statuses[(GROUP, uid)] = "member"
    await feed(message(GROUP, ADMIN, f"Поженить пару {USER} {partner}"))
    assert await app.repo.marriage_of(GROUP, USER)
    await feed(message(GROUP, ADMIN, "Авторазвод браков вкл"))
    user = User(id=partner, first_name="Тест", is_bot=False)
    session.statuses[(GROUP, partner)] = "left"
    await feed(
        {
            "chat_member": ChatMemberUpdated(
                chat=Chat(id=GROUP, type="supergroup"),
                from_user=user,
                date=dt.datetime.now(dt.UTC),
                old_chat_member=ChatMemberMember(user=user),
                new_chat_member=ChatMemberLeft(user=user),
            )
        }
    )
    assert not await app.repo.marriage_of(GROUP, USER)
    session.statuses[(GROUP, partner)] = "member"
    await feed(message(GROUP, ADMIN, f"Поженить пару {USER} {partner}"))
    await feed(message(GROUP, ADMIN, "Сброс браков"))
    token = session.of(SendMessage)[-1].reply_markup.inline_keyboard[0][0].callback_data
    assert await app.repo.marriage_of(GROUP, USER)
    await feed(_cb(ADMIN, token, GROUP, "supergroup"))
    assert not await app.repo.marriage_of(GROUP, USER)


async def test_merging_pairs_is_atomic(world):
    _, app, _, _ = world
    results = await asyncio.gather(
        app.repo.marry(GROUP, (42, "А"), (43, "Б")),
        app.repo.marry(GROUP, (44, "В"), (42, "А")),
    )
    assert sum(results) == 1
    assert len(await app.repo.marriage_list(GROUP, 1)) == 1


async def test_detective_is_private_and_checks_membership(world):
    session, app, feed, message = world
    partner, other = USER + 1, USER + 2
    shared, inaccessible, foreign = -10071, -10072, -10073
    await app.repo.marry(GROUP, (USER, "Я"), (partner, "Партнёр"))
    for gid, title in ((shared, "Общая"), (inaccessible, "Закрытая"), (foreign, "Чужой бот")):
        await app.repo.register_group(gid, title)
        assert await app.repo.marry(gid, (partner, "Партнёр"), (other, "Вторая пара"))
    await app.repo.update_group(foreign, owner_bot_id=8989)
    for gid in (GROUP, shared, foreign):
        session.statuses[(gid, USER)] = "member"
    await app.repo.luna_credit(USER, 20, "test")
    await feed(message(GROUP, USER, "Сыщик"))
    prompt = next(msg for msg in reversed(session.of(SendMessage)) if msg.chat_id == USER)
    token = prompt.reply_markup.inline_keyboard[0][0].callback_data
    await feed(_cb(other, token))
    assert await app.repo.luna_balance(USER) == 20
    await feed(_cb(USER, token))
    await feed(_cb(USER, token))
    assert await app.repo.luna_balance(USER) == 10
    reports = [msg for msg in session.of(SendMessage) if "Вторая пара" in msg.text]
    assert len(reports) == 1 and reports[0].chat_id == USER
    assert "Общая" in reports[0].text
    assert "Закрытая" not in reports[0].text and "Чужой бот" not in reports[0].text


async def test_detective_refunds_undelivered_report(world, monkeypatch):
    from aiogram.exceptions import TelegramForbiddenError

    session, app, feed, message = world
    await app.repo.marry(GROUP, (USER, "Я"), (USER + 1, "Партнёр"))
    session.statuses[(GROUP, USER)] = "member"
    await app.repo.luna_credit(USER, 10, "test")
    await feed(message(GROUP, USER, "Детектив"))
    prompt = next(msg for msg in reversed(session.of(SendMessage)) if msg.chat_id == USER)
    token = prompt.reply_markup.inline_keyboard[0][0].callback_data
    original = session.make_request

    async def blocked(bot, method, timeout=None):
        if isinstance(method, SendMessage) and method.chat_id == USER:
            raise TelegramForbiddenError(method=method, message="bot was blocked")
        return await original(bot, method, timeout)

    monkeypatch.setattr(session, "make_request", blocked)
    await feed(_cb(USER, token))
    assert await app.repo.luna_balance(USER) == 10
    assert {row.kind for row in await app.repo.luna_history(USER)} >= {"marriage_detective", "detective_refund"}


async def test_detective_recovery_is_idempotent(world, monkeypatch):
    _, app, _, _ = world
    now = app.repo.now()
    monkeypatch.setattr(app.repo, "now", lambda: now)
    await app.repo.luna_credit(USER, 20, "test")
    for charge in ("lost", "sent"):
        paid, _ = await app.repo.luna_debit_external(USER, 10, "detective_hold", external_id=charge)
        assert paid
    await app.repo.finish_detective("sent", delivered=True)
    await app.repo.refund_expired_detectives()
    assert await app.repo.luna_balance(USER) == 0
    now += 301
    await asyncio.gather(app.repo.refund_expired_detectives(), app.repo.refund_expired_detectives())
    assert await app.repo.luna_balance(USER) == 10
    history = await app.repo.luna_history(USER)
    assert sum(row.kind == "detective_refund" for row in history) == 1
