"""Удобство в личке: свайп прячет кнопки, служебные сообщения исчезают,
алиасы вместо кнопок, краткая и полная справка, поиск по справке."""

from __future__ import annotations

import json
import sqlite3

from aiogram.methods import (
    AnswerCallbackQuery,
    AnswerInlineQuery,
    DeleteMessage,
    EditMessageText,
    SendMessage,
    SendRichMessage,
)
from aiogram.types import InlineQuery, ReplyKeyboardMarkup, User

from bot import keyboards as kbm
from bot.database import create_engine
from bot.help_docs import SECTIONS, search
from bot.services.telegraph import anchor, build_content, to_nodes

from . import test_e2e
from .test_buttons import _cb
from .test_e2e import ADMIN, GROUP, USER

world = test_e2e.world


def _deleted(session, chat_id: int) -> set[int]:
    return {d.message_id for d in session.of(DeleteMessage) if d.chat_id == chat_id}


def test_reply_keyboards_can_be_hidden_by_swipe():
    for markup in (kbm.main_menu(), kbm.pick_resource(), kbm.pick_trusted()):
        assert markup.is_persistent is False


async def test_menu_press_stays_in_chat(world):
    """Сообщения человека бот не удаляет — ни команды, ни нажатия кнопок меню."""
    session, _app, feed, message = world
    upd = message(ADMIN, ADMIN, kbm.BTN_GROUPS)
    await feed(upd)
    assert upd["message"].message_id not in _deleted(session, ADMIN)


async def test_cancel_returns_menu_and_keeps_one_line(world):
    session, _app, feed, message = world
    await feed(_cb(ADMIN, f"pa:{GROUP}:add"))
    prompt_id = session._mid  # подсказка с кнопками выбора канала
    await feed(message(ADMIN, ADMIN, kbm.BTN_CANCEL))
    first = session.of(SendMessage)[-1]
    assert first.text == "Отменено." and isinstance(first.reply_markup, ReplyKeyboardMarkup)
    first_id = session._mid
    assert prompt_id in _deleted(session, ADMIN)  # кнопки выбора убраны
    # Ещё раз — предыдущая строка «Отменено» удаляется, в чате остаётся одна.
    await feed(_cb(ADMIN, f"pa:{GROUP}:trust"))
    await feed(message(ADMIN, ADMIN, "отмена"))
    assert first_id in _deleted(session, ADMIN)


async def test_short_notes_disappear(world):
    session, app, feed, message = world
    await feed(_cb(ADMIN, f"pa:{GROUP}:cth"))
    await feed(message(ADMIN, ADMIN, "1 1"))  # ошибка ввода
    error_id = session._mid
    assert error_id not in _deleted(session, ADMIN)
    await app.tidy.flush()  # таймер истёк
    assert error_id in _deleted(session, ADMIN)


async def test_text_aliases_work_like_buttons(world):
    session, _app, feed, message = world
    await feed(message(ADMIN, ADMIN, "группы"))
    assert "<table" in session.of(SendRichMessage)[-1].rich_message.html
    await feed(message(ADMIN, ADMIN, "Статус"))
    assert "Статус" in session.of(SendRichMessage)[-1].rich_message.html


async def test_brief_help_with_full_guide_button(world):
    session, app, feed, message = world
    app.help_url = "https://telegra.ph/Spravka-test"
    await feed(message(USER, USER, "помощь"))
    sent = session.of(SendRichMessage)[-1]
    assert "Кратко" in sent.rich_message.html
    urls = [b.url for row in sent.reply_markup.inline_keyboard for b in row]
    assert "https://telegra.ph/Spravka-test" in urls


async def test_full_help_stays_available_without_telegraph(world):
    session, _app, feed, message = world
    await feed(message(USER, USER, "/help"))
    sent = session.of(SendRichMessage)[-1]
    full = next(b for row in sent.reply_markup.inline_keyboard for b in row if b.text == "Полная справка")
    assert full.callback_data == "help:menu"
    await feed(_cb(USER, full.callback_data))
    edited = session.of(EditMessageText)[-1]
    assert "Разделы справки" in edited.rich_message.html
    assert {b.callback_data for row in edited.reply_markup.inline_keyboard for b in row} >= {
        f"hs:{section.key}" for section in SECTIONS
    }
    await feed(message(GROUP, USER, "/help"))
    assert "?start=help_full" in session.of(SendMessage)[-1].text
    await feed(message(USER, USER, "/start help_full"))
    assert "Разделы справки" in session.of(SendRichMessage)[-1].rich_message.html


async def test_multibot_help_uses_main_bot_for_inline_search(world):
    session, app, feed, message = world
    app.main_bot_username = "CentralBinaBot"
    app.help_url = "https://telegra.ph/Spravka-test"
    search_url = "https://t.me/CentralBinaBot?start=help_inline"

    await feed(message(USER, USER, "/help"))
    buttons = {b.text: b for row in session.of(SendRichMessage)[-1].reply_markup.inline_keyboard for b in row}
    assert buttons["Полная справка"].url == app.help_url
    assert buttons["Поиск в любом чате"].url == search_url
    assert buttons["Поиск в любом чате"].switch_inline_query_current_chat is None

    await feed(message(USER, USER, "помощь как подключить"))
    buttons = {b.text: b for row in session.of(SendRichMessage)[-1].reply_markup.inline_keyboard for b in row}
    assert buttons["Новый поиск"].url == search_url
    await feed(message(GROUP, USER, "/help"))
    assert "@CentralBinaBot мут" in session.of(SendMessage)[-1].text


async def test_main_bot_inline_search_link_opens_chat_picker(world):
    session, app, feed, message = world
    app.main_bot_username = app.bot_username
    await feed(message(USER, USER, "/start help_inline"))
    sent = session.of(SendMessage)[-1]
    button = sent.reply_markup.inline_keyboard[0][0]
    assert f"@{app.bot_username}" in sent.text
    assert button.switch_inline_query == ""
    assert button.switch_inline_query_current_chat is None


async def test_help_search_variants(world):
    session, _app, feed, message = world
    for query, title in (("помощь мут", "Мут"), ("/help бан", "Бан"), ("?реклама", "Реклама (бета)")):
        await feed(message(USER, USER, query))
        assert f"<h4>{title}</h4>" in session.of(SendRichMessage)[-1].rich_message.html, query


async def test_help_quick_search_opens_a_matching_section(world):
    session, _app, feed, message = world
    await feed(_cb(USER, "help:menu"))
    keyboard = session.of(EditMessageText)[-1].reply_markup.inline_keyboard
    assert keyboard[0][0].callback_data == "help:search"
    await feed(_cb(USER, keyboard[0][0].callback_data))
    await feed(message(USER, USER, "как подключить"))
    keyboard = session.of(SendRichMessage)[-1].reply_markup.inline_keyboard
    start = next(button for row in keyboard for button in row if button.callback_data == "hs:start")
    await feed(_cb(USER, start.callback_data))
    assert "Быстрый старт" in session.of(EditMessageText)[-1].rich_message.html

    await feed(message(USER, USER, "/start help_search"))
    await feed(message(USER, USER, "мут"))
    assert "<h4>Мут</h4>" in session.of(SendRichMessage)[-1].rich_message.html


async def test_search_ranking():
    assert search("мут")[0].key == "mute"
    assert search("как подключить")[0].key == "start"
    assert search("ничего такого xyz") == []


async def test_inline_search(world):
    session, _app, feed, _message = world
    q = InlineQuery(id="q1", from_user=User(id=USER, is_bot=False, first_name="u"), query="бан", offset="")
    await feed({"inline_query": q})
    answer = session.of(AnswerInlineQuery)[-1]
    assert answer.results[0].title == "Бан"


async def test_group_help_is_public_and_stays(world):
    session, app, feed, message = world
    await feed(message(GROUP, USER, "/help"))
    assert not [m for m in session.of(SendMessage) if m.ephemeral_message_parameters]
    assert not app.tidy._timers  # справка и команда остаются


async def test_group_help_is_short(world):
    """В группе — только подсказка «мут?», поиск и ссылка на полную справку."""
    session, app, feed, message = world
    app.help_url = "https://telegra.ph/Spravka-test"
    await feed(message(GROUP, USER, "/help"))
    lines = session.of(SendMessage)[-1].text.splitlines()
    assert len(lines) == 3
    assert "мут?" in lines[0] and "Поиск" in lines[1] and "Полная справка" in lines[2]


def test_telegraph_page_has_contents_with_anchors():
    content = build_content("testbot", SECTIONS)
    flat = str(content)
    assert content[0] == {"tag": "h3", "children": ["Содержание"]}
    assert content[1]["children"][0]["attrs"]["href"] == "https://t.me/testbot?start=help_search"
    assert all(f"#{anchor(section.title)}" in flat for section in SECTIONS)
    assert len(json.dumps(content, ensure_ascii=False, separators=(",", ":")).encode()) < 64_000
    assert f"#{anchor('Реклама')}" in flat and "Содержание" in flat
    assert to_nodes("a <b>b</b> <code>c</code>") == [
        "a ",
        {"tag": "b", "children": ["b"]},
        " ",
        {"tag": "code", "children": ["c"]},
    ]


async def test_old_database_gets_new_column(tmp_path):
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.execute(
        "CREATE TABLE groups (chat_id BIGINT PRIMARY KEY, title VARCHAR(255), sub_enabled BOOLEAN,"
        " flood_enabled BOOLEAN, flood_window INTEGER, captcha_threshold INTEGER, mute_threshold INTEGER,"
        " mute_minutes INTEGER, created_at BIGINT)"
    )
    con.execute("INSERT INTO groups VALUES (-1, 'Старая', 1, 1, 10, 8, 14, 30, 0)")
    con.commit()
    con.close()
    engine = await create_engine(f"sqlite+aiosqlite:///{path}")
    await engine.dispose()
    con = sqlite3.connect(path)
    assert con.execute("SELECT ads_enabled FROM groups").fetchone() == (1,)
    con.close()


async def test_simple_panel(world):
    """Главный экран — разделы; тонкие настройки открываются внутри."""
    session, app, feed, _message = world
    from aiogram.methods import EditMessageText

    from bot import keyboards as kb

    group = await app.repo.get_group(GROUP)
    actions = [b.callback_data.split(":")[-1] for row in kb.panel(group).inline_keyboard for b in row]
    assert {"stats", "spam", "people", "settings"} <= set(actions)
    assert "mod" not in actions
    assert all(b.text != "Модерация" for row in kb.panel(group).inline_keyboard for b in row)
    assert "show" not in actions
    assert not {"mute", "warns", "cth", "tsub", "flood", "tads", "list"} & set(actions)
    assert sum(len(row) for row in kb.panel(group).inline_keyboard) <= 8

    await feed(_cb(ADMIN, f"pa:{GROUP}:spam"))
    shown = session.of(EditMessageText)[-1]
    assert "Защита сообщества" in (shown.text or shown.rich_message.html)
    assert "OPENAI_API_KEY" not in (shown.text or shown.rich_message.html)
    spam_actions = [b.callback_data.split(":")[-1] for row in shown.reply_markup.inline_keyboard for b in row]
    assert "ads" in spam_actions and not {"tads", "adlevel", "adwatch", "adallow"} & set(spam_actions)
    await feed(_cb(ADMIN, f"pa:{GROUP}:ads"))
    ads = session.of(EditMessageText)[-1]
    ads_html = ads.text or ads.rich_message.html
    assert "Реклама" in ads_html and "Порог рекламы" in ads_html
    ads_actions = [b.callback_data.split(":")[2] for row in ads.reply_markup.inline_keyboard for b in row]
    assert {"tads", "adlevel", "adwatch", "adallow", "spam"} <= set(ads_actions)
    await feed(_cb(ADMIN, f"pa:{GROUP}:flood"))
    edit = session.of(EditMessageText)[-1]
    shown = edit.text or edit.rich_message.html
    assert "Антифлуд" in shown and "обычно" in shown
    await feed(_cb(ADMIN, f"pv:{GROUP}:c:5:10"))  # строго
    assert (await app.repo.get_group(GROUP)).captcha_threshold == 5
    await feed(_cb(ADMIN, f"pa:{GROUP}:tflood"))
    assert not (await app.repo.get_group(GROUP)).flood_enabled

    await feed(_cb(ADMIN, f"pa:{GROUP}:settings"))
    datas = [b.callback_data for row in session.of(EditMessageText)[-1].reply_markup.inline_keyboard for b in row]
    assert f"pa:{GROUP}:drop" in datas and f"pa:{GROUP}:tsub:0" in datas

    await feed(_cb(ADMIN, f"pa:{GROUP}:list"))
    datas = [b.callback_data for row in session.of(EditMessageText)[-1].reply_markup.inline_keyboard for b in row]
    assert datas[:2] == [f"pa:{GROUP}:add", f"pa:{GROUP}:del"]


async def test_help_sections_are_interactive(world):
    session, _app, feed, message = world
    await feed(message(USER, USER, "/help"))
    kb = session.of(SendRichMessage)[-1].reply_markup
    datas = [b.callback_data for row in kb.inline_keyboard for b in row]
    assert "help:menu" in datas

    await feed(_cb(USER, "help:menu"))
    menu = session.of(EditMessageText)[-1]
    assert "Разделы справки" in (menu.text or menu.rich_message.html)
    datas = [b.callback_data for row in menu.reply_markup.inline_keyboard for b in row]
    assert "hs:mute" in datas and "hs:luna" in datas and "help:home" in datas

    await feed(_cb(USER, "hs:mute"))
    section = session.of(EditMessageText)[-1]
    shown = section.text or section.rich_message.html
    assert "<h4>Мут</h4>" in shown and "Как писать" in shown
    datas = [b.callback_data for row in section.reply_markup.inline_keyboard for b in row]
    assert "help:menu" in datas and "help:home" in datas

    await feed(_cb(USER, "help:home"))
    home = session.of(EditMessageText)[-1]
    assert "Кратко" in (home.text or home.rich_message.html)


async def test_help_section_unknown_and_group_rejected(world):
    session, _app, feed, _message = world
    await feed(_cb(USER, "hs:nope"))
    assert any("не найден" in a.text.lower() for a in session.of(AnswerCallbackQuery) if a.show_alert)
    await feed(_cb(USER, "help:menu", chat_id=GROUP, chat_type="supergroup"))
    assert any("личке" in a.text.lower() for a in session.of(AnswerCallbackQuery) if a.show_alert)


async def test_help_search_aliases_and_pagination(world):
    session, _app, feed, message = world
    for query in ("search бан", "find бан", "/find бан", "найти бан"):
        await feed(message(USER, USER, query))
        shown = session.of(SendRichMessage)[-1].rich_message.html
        assert "/ban" in shown and "<h4>" in shown, query

    await feed(message(USER, USER, "поиск группа"))
    first = session.of(SendRichMessage)[-1]
    datas = [b.callback_data for row in first.reply_markup.inline_keyboard for b in row]
    assert "help:page:1" in datas
    await feed(_cb(USER, "help:page:1"))
    second = session.of(EditMessageText)[-1]
    shown = second.text or second.rich_message.html
    assert "Страница 2" in shown
    datas = [b.callback_data for row in second.reply_markup.inline_keyboard for b in row]
    assert "help:page:0" in datas


async def test_help_page_without_query_explains(world):
    session, app, feed, _message = world
    from bot.handlers import private as private_handler

    private_handler._HELP_QUERIES.pop((app.gw.bot_id, USER, USER), None)
    await feed(_cb(USER, "help:page:0"))
    assert any("заново" in a.text.lower() for a in session.of(AnswerCallbackQuery) if a.show_alert)


async def test_empty_groups_offers_connect_button(world):
    session, _app, feed, message = world
    await feed(message(USER, USER, "Мои группы"))
    sent = session.of(SendMessage)[-1]
    assert isinstance(sent.reply_markup, ReplyKeyboardMarkup)
    buttons = [b for row in sent.reply_markup.keyboard for b in row]
    assert any(b.text == "Подключить группу" and b.request_chat for b in buttons)
    assert any(b.text == "Отмена" for b in buttons)
