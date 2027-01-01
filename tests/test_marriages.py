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
    now += 86400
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
    await feed(message(GROUP, ADMIN, "Брак цена продления 2"))
    await app.repo.luna_credit(USER, 20, "test")
    await feed(message(GROUP, USER, "Продлить брак 3"))
    token = session.of(SendMessage)[-1].reply_markup.inline_keyboard[0][0].callback_data
    await feed(_cb(partner, token, GROUP, "supergroup"))
    assert await app.repo.luna_balance(USER) == 20
    await feed(_cb(USER, token, GROUP, "supergroup"))
    await feed(_cb(USER, token, GROUP, "supergroup"))
    assert await app.repo.luna_balance(USER) == 14
    assert (await app.repo.marriage_of(GROUP, USER)).expires_at == before.expires_at + 3 * 86400
    await feed(message(GROUP, USER, "Продлить брак 3"))
    token = session.of(SendMessage)[-1].reply_markup.inline_keyboard[0][0].callback_data
    await feed(message(GROUP, ADMIN, "Брак цена продления 4"))
    await feed(_cb(USER, token, GROUP, "supergroup"))
    assert await app.repo.luna_balance(USER) == 14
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
