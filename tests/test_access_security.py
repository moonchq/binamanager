"""Границы доступа: dev-панель только для фиксированного DEV_ID основного бота.

OWNER_IDS, роль администратора группы, владение мультиботом и контекст
персонального бота не открывают /a, /admin, /backup, ad:* и ow:*.
"""

from __future__ import annotations

import sqlite3

from aiogram.methods import AnswerCallbackQuery, EditMessageText, SendDocument, SendMessage, SendRichMessage

from bot.handlers.common import is_developer

from . import test_e2e
from .test_buttons import _cb
from .test_e2e import ADMIN, GROUP, USER
from .test_moderation import OWNER

world = test_e2e.world


def _sent_texts(session, chat_id: int) -> list[str]:
    return [m.text for m in session.of(SendRichMessage) if m.chat_id == chat_id] + [
        m.text for m in session.of(SendMessage) if m.chat_id == chat_id
    ]


async def test_private_dev_commands_and_callbacks_closed_for_non_dev(world, tmp_path):
    session, app, feed, message = world
    # Даже если изменяемый OWNER_IDS включает пользователя — это не доступ к панели.
    app.perms.owner_ids = frozenset({USER, ADMIN, OWNER})
    app.dev_id = OWNER
    db = tmp_path / "bot.db"
    sqlite3.connect(db).close()
    app.db_path = db

    for user_id in (USER, ADMIN):
        before_edits = len(session.of(EditMessageText))
        before_docs = len(session.of(SendDocument))

        await feed(message(user_id, user_id, "/a"))
        assert "Панель создателя" not in " ".join(_sent_texts(session, user_id))

        await feed(message(user_id, user_id, "/admin"))
        await feed(message(user_id, user_id, "админ меню"))
        await feed(message(user_id, user_id, "/backup"))
        await feed(message(user_id, user_id, "бэкап"))
        assert len(session.of(SendDocument)) == before_docs

        for data in ("ow:home", "ow:g", "ow:users", "ad:menu", "ad:backup", "me"):
            await feed(_cb(user_id, data))
        # Ни одна dev-кнопка не изменила сообщение и не выполнила действие.
        assert len(session.of(EditMessageText)) == before_edits
        alerts = [a for a in session.of(AnswerCallbackQuery) if a.show_alert]
        assert alerts and all(
            "владельцу" in (a.text or "").lower() or "только" in (a.text or "").lower() for a in alerts[-6:]
        )
        assert not is_developer(app, user_id)

    # DEV_ID не открывает /a. Нужен отдельный OWNER_ID и соответствующий бот.
    app.perms.owner_ids = frozenset()
    await feed(_cb(OWNER, "ow:home"))
    assert not session.of(EditMessageText)
    app.panel_owner_id, app.panel_bot_id = OWNER, 123456
    await feed(message(OWNER, OWNER, "/a"))
    await feed(_cb(OWNER, "ow:home"))
    assert session.of(EditMessageText)[-1].chat_id == OWNER


async def test_personal_bot_context_never_grants_dev_access(world, tmp_path):
    session, app, feed, message = world
    app.dev_id = OWNER
    app.perms.owner_ids = frozenset({OWNER})
    app.main_bot_id = app.gw.bot_id + 1  # этот контекст обслуживает персональный бот
    db = tmp_path / "bot.db"
    sqlite3.connect(db).close()
    app.db_path = db

    assert not is_developer(app, OWNER)
    edits_before = len(session.of(EditMessageText))
    docs_before = len(session.of(SendDocument))

    await feed(message(OWNER, OWNER, "/a"))
    assert "Панель создателя" not in " ".join(_sent_texts(session, OWNER))
    await feed(message(OWNER, OWNER, "/admin"))
    await feed(message(OWNER, OWNER, "/backup"))
    await feed(message(OWNER, OWNER, "бэкап"))
    for data in ("ow:home", "ad:menu", "me", f"me:{GROUP}:um"):
        await feed(_cb(OWNER, data))

    assert len(session.of(EditMessageText)) == edits_before
    assert len(session.of(SendDocument)) == docs_before
    # В личном кабинете персонального бота нет кнопки самообслуживания разработчика.
    await feed(message(OWNER, OWNER, "/me"))
    card = [m for m in session.of(SendRichMessage) if m.chat_id == OWNER][-1]
    datas = [b.callback_data for row in card.reply_markup.inline_keyboard for b in row]
    assert "me" not in datas and "ad:menu" not in datas


async def test_multibot_owner_does_not_get_dev_panel(world):
    session, app, feed, message = world
    app.dev_id = OWNER
    # Пользователь владеет собственным мультиботом, но это не даёт dev-доступа.
    await app.repo.create_personal_bot(
        owner_id=USER,
        bot_token_hash="hash-user-bot",
        bot_name="User bot",
        bot_username="user_bot",
        encrypted_token="encrypted",
        telegram_bot_id=555,
    )
    assert (await app.repo.list_personal_bots(USER))[0].owner_id == USER

    await feed(message(USER, USER, "/a"))
    assert "Панель создателя" not in " ".join(_sent_texts(session, USER))
    await feed(message(USER, USER, "/admin"))
    await feed(_cb(USER, "ow:home"))
    assert all("Панель создателя" not in t for t in _sent_texts(session, USER))
    # Свой пользовательский раздел мультиботов ему по-прежнему доступен.
    await feed(message(USER, USER, "Мультибот"))
    bots = [m for m in session.of(SendRichMessage) if m.chat_id == USER][-1]
    assert "user_bot" in bots.rich_message.html


async def test_dev_callbacks_require_private_chat(world):
    session, app, feed, _message = world
    app.dev_id = OWNER
    before = len(session.of(EditMessageText))
    await feed(_cb(OWNER, "ow:home", chat_id=GROUP, chat_type="supergroup"))
    await feed(_cb(OWNER, "ad:menu", chat_id=GROUP, chat_type="supergroup"))
    assert len(session.of(EditMessageText)) == before
    alerts = session.of(AnswerCallbackQuery)
    assert alerts and all(a.show_alert for a in alerts[-2:])


async def test_settings_filters_do_not_open_dev_panel(world):
    session, app, feed, message = world
    app.dev_id = OWNER
    # «/settings» — пользовательская панель групп, а не /a разработчика.
    await feed(message(USER, USER, "/settings"))
    assert all("Панель создателя" not in t for t in _sent_texts(session, USER))
