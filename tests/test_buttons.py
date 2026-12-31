"""Сквозные тесты интерфейса на кнопках: главное меню, выбор чатов и
пользователей окном Telegram, пресеты, автоподключение группы, кнопки
внутри rich-сообщений."""

from __future__ import annotations

import datetime as dt

from aiogram.methods import AnswerCallbackQuery, SendMessage, SendRichMessage
from aiogram.types import (
    CallbackQuery,
    Chat,
    ChatMemberLeft,
    ChatMemberMember,
    ChatMemberUpdated,
    ChatShared,
    InlineKeyboardMarkup,
    Message,
    ReplyKeyboardMarkup,
    SharedUser,
    User,
    UsersShared,
)

from bot import keyboards as kbm

from . import test_e2e
from .test_e2e import ADMIN, BOT_ID, GROUP, USER

world = test_e2e.world  # общая фикстура

GROUP2, CHANNEL2 = -100222, -100902


def _cb(user_id: int, data: str, chat_id: int | None = None, chat_type: str = "private") -> dict:
    title = "Группа" if chat_type != "private" else None
    chat = Chat(id=chat_id if chat_id is not None else user_id, type=chat_type, title=title)
    return {
        "callback_query": CallbackQuery(
            id=f"cb-{data}",
            from_user=User(id=user_id, is_bot=False, first_name="u"),
            chat_instance="x",
            data=data,
            message=Message(message_id=900, date=dt.datetime.now(), chat=chat),
        )
    }


def _private(user_id: int, **fields) -> dict:
    return {
        "message": Message(
            message_id=800,
            date=dt.datetime.now(),
            chat=Chat(id=user_id, type="private"),
            from_user=User(id=user_id, is_bot=False, first_name="u"),
            **fields,
        )
    }


def _bot_added(chat_id: int, by: int) -> dict:
    bot_user = User(id=BOT_ID, is_bot=True, first_name="bot")
    return {
        "my_chat_member": ChatMemberUpdated(
            chat=Chat(id=chat_id, type="supergroup", title="Свежая"),
            from_user=User(id=by, is_bot=False, first_name="u"),
            date=dt.datetime.now(),
            old_chat_member=ChatMemberLeft(user=bot_user),
            new_chat_member=ChatMemberMember(user=bot_user),
        )
    }


def _buttons(markup) -> list:
    rows = markup.keyboard if isinstance(markup, ReplyKeyboardMarkup) else markup.inline_keyboard
    return [b for row in rows for b in row]


async def test_start_shows_reply_menu_and_rich_buttons(world):
    session, _app, feed, message = world
    await feed(message(USER, USER, "/start"))
    welcome = session.of(SendRichMessage)[0]
    assert isinstance(welcome.reply_markup, ReplyKeyboardMarkup)
    labels = [b.text for b in _buttons(welcome.reply_markup)]
    assert labels == [kbm.BTN_GROUPS, kbm.BTN_MULTIBOT, kbm.BTN_PROFILE, kbm.BTN_BUY, kbm.BTN_HELP]
    assert labels == ["Мои группы", "Мультибот", "Профиль", "Купить Luna", "Помощь"]
    # Кнопка внутри rich-сообщения: «добавить в группу» сразу с правами.
    html = welcome.rich_message.html
    assert "<tg-button" in html
    assert "startgroup=setup&amp;admin=delete_messages+restrict_members+invite_users" in html


async def test_menu_button_opens_panel(world):
    session, _app, feed, message = world
    await feed(message(ADMIN, ADMIN, kbm.BTN_GROUPS))
    panel = session.of(SendRichMessage)[-1]
    assert "<table" in panel.rich_message.html
    assert isinstance(panel.reply_markup, InlineKeyboardMarkup)


async def test_status_button(world):
    session, _app, feed, message = world
    await feed(message(ADMIN, ADMIN, kbm.BTN_STATUS))
    assert "Статус" in session.of(SendRichMessage)[-1].rich_message.html


async def test_connect_group_via_chat_picker(world):
    session, app, feed, _message = world
    session.statuses.update({(GROUP2, BOT_ID): "creator", (GROUP2, ADMIN): "creator"})
    await feed(_private(ADMIN, chat_shared=ChatShared(request_id=kbm.REQ_CONNECT_GROUP, chat_id=GROUP2, title="Новая")))
    group = await app.repo.get_group(GROUP2)
    assert group is not None and group.title == "Новая"
    note = [m for m in session.of(SendMessage) if m.chat_id == ADMIN][-1]
    # Главное меню не менялось (кнопка выбора — в нём же), поэтому подтверждение
    # без клавиатуры и исчезает само.
    assert "подключена" in note.text and note.reply_markup is None
    assert "<table" in session.of(SendRichMessage)[-1].rich_message.html  # панель


async def test_connect_group_picker_requires_admin(world):
    session, app, feed, _message = world
    session.statuses[(GROUP2, BOT_ID)] = "creator"  # USER там не админ
    await feed(_private(USER, chat_shared=ChatShared(request_id=kbm.REQ_CONNECT_GROUP, chat_id=GROUP2, title="X")))
    assert await app.repo.get_group(GROUP2) is None


async def test_add_channel_via_chat_picker(world):
    session, app, feed, _message = world
    session.chats[CHANNEL2] = ("channel", "Новости", "news")
    session.statuses[(CHANNEL2, BOT_ID)] = "creator"
    await feed(_cb(ADMIN, f"pa:{GROUP}:add"))
    prompt = session.of(SendMessage)[-1]
    pick = [b for b in _buttons(prompt.reply_markup) if b.request_chat]
    assert {b.request_chat.chat_is_channel for b in pick} == {True, False}

    await feed(_private(ADMIN, chat_shared=ChatShared(request_id=kbm.REQ_RES_CHANNEL, chat_id=CHANNEL2)))
    assert "https://t.me/news" in {r.url for r in await app.repo.list_resources(GROUP)}
    assert isinstance(session.of(SendMessage)[-1].reply_markup, ReplyKeyboardMarkup)  # вернулось главное меню


async def test_channel_where_bot_is_not_admin_is_rejected(world):
    session, app, feed, _message = world
    session.chats[CHANNEL2] = ("channel", "Чужой", "alien")
    await feed(_cb(ADMIN, f"pa:{GROUP}:add"))
    await feed(_private(ADMIN, chat_shared=ChatShared(request_id=kbm.REQ_RES_CHANNEL, chat_id=CHANNEL2)))
    assert len(await app.repo.list_resources(GROUP)) == 1
    assert "администратором" in session.of(SendMessage)[-1].text


async def test_chat_picker_without_panel_is_ignored(world):
    session, app, feed, _message = world
    session.chats[CHANNEL2] = ("channel", "Новости", "news")
    await feed(_private(ADMIN, chat_shared=ChatShared(request_id=kbm.REQ_RES_CHANNEL, chat_id=CHANNEL2)))
    assert len(await app.repo.list_resources(GROUP)) == 1


async def test_trusted_via_user_picker(world):
    _session, app, feed, _message = world
    await feed(_cb(ADMIN, f"pa:{GROUP}:trust"))
    await feed(
        _private(
            ADMIN,
            users_shared=UsersShared(
                request_id=kbm.REQ_TRUSTED,
                users=[SharedUser(user_id=77), SharedUser(user_id=78)],
            ),
        )
    )
    assert await app.repo.is_trusted(GROUP, 77) and await app.repo.is_trusted(GROUP, 78)


async def test_cancel_button_leaves_input(world):
    _session, app, feed, message = world
    await feed(_cb(ADMIN, f"pa:{GROUP}:trust"))
    await feed(message(ADMIN, ADMIN, kbm.BTN_CANCEL))
    await feed(message(ADMIN, ADMIN, "77"))  # больше не считается вводом
    assert not await app.repo.is_trusted(GROUP, 77)


async def test_preset_buttons(world):
    session, app, feed, _message = world
    await feed(_cb(ADMIN, f"pv:{GROUP}:c:5:10"))
    await feed(_cb(ADMIN, f"pv:{GROUP}:m:14:60"))
    g = await app.repo.get_group(GROUP)
    assert (g.captcha_threshold, g.flood_window, g.mute_threshold, g.mute_minutes) == (5, 10, 14, 60)
    # Невалидный пресет отклоняется с объяснением.
    await feed(_cb(ADMIN, f"pv:{GROUP}:m:3:60"))
    assert (await app.repo.get_group(GROUP)).mute_threshold == 14
    assert session.of(AnswerCallbackQuery)[-1].show_alert


async def test_preset_from_non_admin_rejected(world):
    _session, app, feed, _message = world
    await feed(_cb(USER, f"pv:{GROUP}:c:3:10"))
    assert (await app.repo.get_group(GROUP)).captcha_threshold == 8


async def test_bot_added_by_admin_connects_without_commands(world):
    session, app, feed, _message = world
    session.statuses.update({(GROUP2, ADMIN): "creator", (GROUP2, BOT_ID): "member"})
    await feed(_bot_added(GROUP2, ADMIN))
    assert await app.repo.get_group(GROUP2) is not None
    msg = session.of(SendMessage)[-1]
    assert "подключена" in msg.text and "Выдайте боту права" in msg.text  # бот пока не админ
    assert msg.reply_markup.inline_keyboard[0][0].url.endswith("start=setup")


async def test_bot_added_by_member_shows_connect_button(world):
    session, app, feed, _message = world
    session.statuses.update({(GROUP2, ADMIN): "creator", (GROUP2, BOT_ID): "creator"})
    await feed(_bot_added(GROUP2, USER))
    assert await app.repo.get_group(GROUP2) is None
    btn = session.of(SendMessage)[-1].reply_markup.inline_keyboard[0][0]
    assert btn.callback_data == f"gs:{GROUP2}"

    await feed(_cb(USER, btn.callback_data, chat_id=GROUP2, chat_type="supergroup"))
    assert await app.repo.get_group(GROUP2) is None
    await feed(_cb(ADMIN, btn.callback_data, chat_id=GROUP2, chat_type="supergroup"))
    assert await app.repo.get_group(GROUP2) is not None


async def test_rich_buttons_fallback_to_inline_keyboard(world):
    session, _app, feed, message = world
    session.reject_rich = True
    await feed(message(USER, USER, kbm.BTN_HELP))
    plain = session.of(SendMessage)[-1]
    assert "<tg-button" not in plain.text
    assert "startgroup=setup&admin=" in plain.reply_markup.inline_keyboard[0][0].url


async def test_rules_message_has_subscribe_buttons_inside(world):
    session, _app, feed, message = world
    await feed(message(USER, USER, f"/start sub_{GROUP}"))
    html = session.of(SendRichMessage)[-1].rich_message.html
    assert 'url="https://t.me/chan"' in html and "<tg-button-row" in html


async def test_stale_button_press_does_not_crash(world, caplog):
    from aiogram.exceptions import TelegramBadRequest

    session, _app, feed, _message = world
    original = session.make_request

    async def stale(bot, method, timeout=None):
        if isinstance(method, AnswerCallbackQuery):
            raise TelegramBadRequest(
                method=method, message="Bad Request: query is too old and response timeout expired"
            )
        return await original(bot, method, timeout)

    session.make_request = stale
    await feed(_cb(ADMIN, "cap:unknown:0"))  # не должно бросить исключение
    assert "Traceback" not in caplog.text


# ---------- премиум-эмодзи ----------
_PLAIN_EMOJI = __import__("re").compile(r"[☀-➿⬀-⯿\U0001F000-\U0001FAFF]")


def _visible_text(html: str) -> str:
    """Текст без <tg-emoji>…</tg-emoji>: в нём не должно остаться обычных эмодзи."""
    import re

    return re.sub(r"<tg-emoji\b[^>]*>.*?</tg-emoji>", "", html, flags=re.DOTALL)


def _all_buttons(session) -> list:
    out = []
    for m in session.of(SendMessage) + session.of(SendRichMessage):
        if m.reply_markup is not None:
            out += _buttons(m.reply_markup)
    return out


async def test_screens_use_only_premium_emoji(world):
    session, _app, feed, message = world
    await feed(message(USER, USER, "/start"))
    await feed(message(USER, USER, f"/start sub_{GROUP}"))
    await feed(message(USER, USER, kbm.BTN_HELP))
    await feed(message(ADMIN, ADMIN, kbm.BTN_GROUPS))
    await feed(message(ADMIN, ADMIN, kbm.BTN_STATUS))
    for action in ("add", "list", "cth", "mute", "trust", "del"):
        await feed(_cb(ADMIN, f"pa:{GROUP}:{action}"))
        await feed(message(ADMIN, ADMIN, kbm.BTN_CANCEL))
    texts = [m.text for m in session.of(SendMessage)] + [m.rich_message.html for m in session.of(SendRichMessage)]
    assert any("<tg-emoji" in t for t in texts)
    for t in texts:
        assert not _PLAIN_EMOJI.search(_visible_text(t).translate(str.maketrans("", "", "🟢⚪🟡🔴"))), t
    buttons = _all_buttons(session)
    assert buttons
    for b in buttons:
        assert not _PLAIN_EMOJI.search(b.text), b.text
        if not getattr(b, "callback_data", None) or not b.callback_data.startswith("cap:"):
            assert b.icon_custom_emoji_id, b.text


async def test_old_keyboard_labels_still_work(world):
    session, _app, feed, message = world
    await feed(message(ADMIN, ADMIN, "⚙️ Мои группы"))
    assert "<table" in session.of(SendRichMessage)[-1].rich_message.html


async def test_rich_fallback_keeps_button_icon(world):
    session, _app, feed, message = world
    session.reject_rich = True
    await feed(message(USER, USER, kbm.BTN_HELP))
    btn = session.of(SendMessage)[-1].reply_markup.inline_keyboard[0][0]
    assert btn.icon_custom_emoji_id and btn.text == "Добавить в группу"
