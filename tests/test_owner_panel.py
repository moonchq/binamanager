"""Панель создателя /a: навигация, переключатели и редактор наказаний."""

from __future__ import annotations

import datetime as dt

from aiogram.methods import EditMessageText, SendRichMessage
from aiogram.types import CallbackQuery, Chat, Message, User

from bot.handlers import multibots as multibot_handler
from bot.services import botmanager
from bot.services.botmanager import BotInfo
from bot.services.punishments import parse_levels
from bot.services.secretbox import TokenCipher

from .conftest import OWNER
from .test_e2e import ADMIN, GROUP, USER
from .test_e2e import world as _world

world = _world


def _cb(data: str) -> dict:
    return {
        "callback_query": CallbackQuery(
            id=f"cb-{data}",
            from_user=User(id=USER, is_bot=False, first_name="Иван"),
            chat_instance="x",
            data=data,
            message=Message(message_id=777, date=dt.datetime.now(), chat=Chat(id=USER, type="private")),
        )
    }


async def test_owner_panel_home_and_group_toggle(world):
    session, app, feed, message = world
    app.dev_id = USER
    app.panel_owner_id, app.panel_bot_id = USER, 123456
    session.statuses[(GROUP, ADMIN)] = "administrator"
    session.statuses[(GROUP, USER)] = "creator"

    await feed(message(USER, USER, "/a"))
    rich = [m for m in session.of(SendRichMessage) if m.chat_id == USER]
    assert rich and "Панель владельца Bina" in rich[-1].rich_message.html

    await feed(_cb("ow:g"))
    edits = session.of(EditMessageText)
    assert edits and "Группы" in edits[-1].rich_message.html

    # Группа видна: USER — создатель Telegram.
    await feed(_cb(f"ow:o:{GROUP}"))
    await feed(_cb(f"ow:t:{GROUP}:mat"))
    group = await app.repo.get_group(GROUP)
    assert group.mat_enabled is True
    # Повторное нажатие выключает.
    await feed(_cb(f"ow:t:{GROUP}:mat"))
    assert (await app.repo.get_group(GROUP)).mat_enabled is False


async def test_owner_panel_punishment_editor_saves_levels(world):
    session, app, feed, _message = world
    app.dev_id = USER
    app.panel_owner_id, app.panel_bot_id = USER, 123456
    session.statuses[(GROUP, ADMIN)] = "administrator"
    session.statuses[(GROUP, USER)] = "creator"

    await feed(_message(USER, USER, "/a"))
    await feed(_cb(f"ow:p:{GROUP}"))
    assert session.of(EditMessageText)
    await feed(_cb(f"ow:k:{GROUP}:mat"))
    await feed(_cb(f"ow:e:{GROUP}:mat:1"))
    await feed(_cb(f"ow:la:{GROUP}:mat:1:dm"))
    setting = await app.repo.get_punishment_setting(GROUP, "mat")
    assert setting is not None and setting.enabled
    levels = parse_levels(setting.levels)
    assert levels and levels[0].action == "delete_mute"

    # Длительность мута сохраняется отдельной кнопкой.
    await feed(_cb(f"ow:lm:{GROUP}:mat:1:600"))
    setting = await app.repo.get_punishment_setting(GROUP, "mat")
    assert parse_levels(setting.levels)[0].mute_duration == 600

    # Предупреждения: сколько нарушений покрывает уровень.
    await feed(_cb(f"ow:la:{GROUP}:mat:1:w"))
    await feed(_cb(f"ow:lw:{GROUP}:mat:1:3"))
    setting = await app.repo.get_punishment_setting(GROUP, "mat")
    level = parse_levels(setting.levels)[0]
    assert level.action == "warn" and level.warn_limit == 3


async def test_non_owner_sees_regular_flow(world):
    session, app, feed, message = world
    app.dev_id = None
    app.perms.owner_ids = frozenset({USER})  # OWNER_IDS не открывает панель
    await feed(message(USER, USER, "/a"))
    rich = [m for m in session.of(SendRichMessage) if m.chat_id == USER]
    assert all("Панель создателя" not in m.rich_message.html for m in rich)


async def test_owner_groups_list_shows_who_added_bot(world):
    session, app, feed, message = world
    app.dev_id = USER
    app.panel_owner_id, app.panel_bot_id = USER, 123456
    session.statuses[(GROUP, ADMIN)] = "administrator"
    session.statuses[(GROUP, USER)] = "creator"
    await app.repo.update_group(GROUP, added_by=USER, added_by_name="Иван")

    await feed(message(USER, USER, "/a"))
    await feed(_cb("ow:g"))
    html = session.of(EditMessageText)[-1].rich_message.html
    assert "Добавил" in html and "Иван" in html


async def test_multibot_ui_creates_paid_bot(world, monkeypatch):
    session, app, feed, message = world
    app.dev_id = USER  # мультиботы доступны любому владельцу, не только dev
    app.cipher = TokenCipher("ui-test-key")
    app.multibots = None
    token = "123456789:AAH-ui-test-token-value_1234567890"

    async def fake_validate(value: str):
        if value == token:
            return BotInfo(555, "ui_bot", "UI Bot"), ""
        return None, "Неверный токен."

    monkeypatch.setattr(botmanager, "validate_token", fake_validate)
    monkeypatch.setattr(multibot_handler, "validate_token", fake_validate)
    assert await app.repo.luna_credit(USER, 500, "test")

    await feed(_cb("mb:new"))
    await feed(_cb("mb:add"))
    tariffs = session.of(EditMessageText)[-1]
    assert "Выгодно" in tariffs.reply_markup.inline_keyboard[3][0].text
    await feed(_cb("mb:plan:m3"))
    await feed(message(USER, USER, token))
    assert any(m.chat_id == USER for m in session.of(SendRichMessage))
    confirm = session.of(SendRichMessage)[-1].reply_markup.inline_keyboard[0][0].callback_data
    await feed(_cb("mb:create"))
    assert not await app.repo.list_personal_bots(USER)
    await feed(_cb(confirm))
    await feed(_cb(confirm))

    bots = await app.repo.list_personal_bots(USER)
    assert len(bots) == 1 and bots[0].bot_username == "ui_bot"
    assert bots[0].subscription_until == bots[0].created_at + 90 * 86400
    assert await app.repo.luna_balance(USER) == 251
    bot_id = bots[0].id
    await feed(_cb(f"mb:plans:{bot_id}"))
    await feed(_cb(f"mb:renew:{bot_id}:m1"))
    confirm_renewal = session.of(EditMessageText)[-1].reply_markup.inline_keyboard[0][0].callback_data
    await feed(_cb(confirm_renewal))
    await feed(_cb(confirm_renewal))
    assert await app.repo.luna_balance(USER) == 152
    assert (await app.repo.get_personal_bot(bot_id)).subscription_until == bots[0].created_at + 120 * 86400


async def test_personal_bot_redirects_multibot_and_rejects_tokens(world, monkeypatch):
    """Панель разработчика нельзя открыть из контекста персонального бота."""
    session, app, feed, message = world
    app.dev_id = USER  # совпадает с DEV_ID, но контекст персонального бота
    app.panel_owner_id, app.panel_bot_id = USER, 123457
    app.main_bot_id = app.gw.bot_id + 1
    assert await app.repo.luna_credit(USER, 500, "test")

    await feed(message(USER, USER, "/a"))
    rich = [m for m in session.of(SendRichMessage) if m.chat_id == USER]
    assert all("Панель создателя" not in m.rich_message.html for m in rich)

    # Каждый callback разработчика также закрыт вне основного бота.
    await feed(_cb("ow:home"))
    assert session.of(EditMessageText) == []
    app.main_bot_username = "BinaUpbot"

    async def unexpected_validation(token):
        raise AssertionError("Personal bot must not validate tokens")

    monkeypatch.setattr(multibot_handler, "validate_token", unexpected_validation)
    for action in ("mb:home", "mb:add", "mb:plan:m1", "mb:create:fake"):
        await feed(_cb(action))
        view = session.of(EditMessageText)[-1]
        assert "Мультиботы" in view.rich_message.html
        assert view.reply_markup.inline_keyboard[0][0].url == "https://t.me/BinaUpbot?start=multibot"

    await feed(message(USER, USER, "123456789:AAH-ui-test-token-value_1234567890"))
    assert session.of(SendRichMessage)[-1].reply_markup.inline_keyboard[0][0].url.endswith("?start=multibot")
    assert await app.repo.list_personal_bots(USER) == []


async def test_personal_bot_buyer_has_no_creator_panel(world):
    """Покупатель персонального бота не входит в OWNER_IDS и панель не видит."""
    session, app, feed, message = world
    app.dev_id = OWNER
    app.panel_owner_id, app.panel_bot_id = USER, 123457
    app.main_bot_id = app.gw.bot_id + 1
    await feed(message(USER, USER, "/a"))
    rich = [m for m in session.of(SendRichMessage) if m.chat_id == USER]
    assert all("Панель создателя" not in m.rich_message.html for m in rich)

    await feed(_cb("ow:home"))
    await feed(_cb("mb:home"))
    assert session.of(EditMessageText)
    assert all(
        "Панель создателя" not in (e.rich_message.html if e.rich_message else "") for e in session.of(EditMessageText)
    )


async def test_personal_bot_has_no_owner_admin_menu(world):
    session, app, feed, message = world
    app.dev_id = USER
    app.panel_owner_id, app.panel_bot_id = USER, 123457
    app.main_bot_id = app.gw.bot_id + 1

    await feed(message(USER, USER, "/admin"))
    rich = [m for m in session.of(SendRichMessage) if m.chat_id == USER]
    assert all("Владелец бота" not in m.rich_message.html for m in rich)


async def test_personal_bot_group_list_is_private_and_paginated(world):
    from .test_buttons import _cb as callback

    session, app, feed, _ = world
    bot = await app.repo.create_personal_bot(USER, "test", "Personal", "personal_bot", "opaque", 404)
    for i in range(6):
        await app.repo.add_bot_group(bot.id, -1000 - i, -1000 - i, f"Room <{i}>")

    await feed(callback(ADMIN, f"mb:groups:{bot.id}:0"))
    assert not session.of(EditMessageText)
    await feed(_cb(f"mb:groups:{bot.id}:0"))
    first = session.of(EditMessageText)[-1]
    assert "Room &lt;0&gt;" in first.rich_message.html and "Room &lt;5&gt;" not in first.rich_message.html
    next_page = first.reply_markup.inline_keyboard[0][-1].callback_data
    await feed(_cb(next_page))
    assert "Room &lt;5&gt;" in session.of(EditMessageText)[-1].rich_message.html
