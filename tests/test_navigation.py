"""Новая навигация: /me, /a и переход в панель из группы."""

from __future__ import annotations

from aiogram.methods import AnswerCallbackQuery, EditMessageText, SendMessage, SendRichMessage

from . import test_e2e
from .test_buttons import _cb
from .test_e2e import ADMIN, GROUP, USER

world = test_e2e.world


def _datas(markup) -> list[str]:
    return [b.callback_data for row in markup.inline_keyboard for b in row]


async def test_me_is_personal_cabinet_for_everyone(world):
    session, _app, feed, message = world
    await feed(message(USER, USER, "/me"))
    card = session.of(SendRichMessage)[-1]
    html = card.rich_message.html
    assert "Баланс Luna" in html and f"tg://user?id={USER}" in html
    datas = _datas(card.reply_markup)
    # Профиль — только данные пользователя; разделы открываются из главного меню.
    assert datas == ["home:show"]
    assert "me:help" not in datas
    assert "ad:menu" not in datas  # чужие не видят владельческие кнопки


async def test_me_owner_sees_owner_tools(world):
    session, _app, feed, message = world
    from .test_moderation import OWNER

    await feed(message(OWNER, OWNER, "/me"))
    card = session.of(SendRichMessage)[-1]
    datas = _datas(card.reply_markup)
    assert "me" in datas and "ad:menu" not in datas


async def test_a_in_group_is_closed_and_settings_remains_available(world):
    session, _app, feed, message = world
    await feed(message(GROUP, ADMIN, "/a"))
    sent = [m for m in session.of(SendMessage) if m.ephemeral_message_parameters]
    assert not sent
    assert "Панель разработчика закрыта" in [m.text for m in session.of(SendMessage) if m.chat_id == GROUP][-1]
    await feed(message(GROUP, ADMIN, "/settings"))
    sent = [m for m in session.of(SendMessage) if m.ephemeral_message_parameters]
    assert sent and f"start=a_{GROUP}" in sent[-1].reply_markup.inline_keyboard[0][0].url


async def test_a_in_group_denied_for_member(world):
    session, _app, feed, message = world
    await feed(message(GROUP, USER, "/a"))
    assert not [m for m in session.of(SendMessage) if m.ephemeral_message_parameters]
    assert "Панель разработчика закрыта" in [m.text for m in session.of(SendMessage) if m.chat_id == GROUP][-1]


async def test_a_in_private_opens_single_group_panel(world):
    session, _app, feed, message = world
    await feed(message(ADMIN, ADMIN, "/a"))
    assert "только владельцу основного бота" in [m.text for m in session.of(SendMessage) if m.chat_id == ADMIN][-1]


async def test_a_owner_only_by_dev_id_on_main_bot(world):
    session, app, feed, message = world
    from .test_moderation import OWNER

    app.perms.owner_ids = frozenset({OWNER, USER})  # OWNER_IDS не даёт доступ
    app.dev_id = OWNER
    await feed(message(OWNER, OWNER, "/a"))
    assert "Панель создателя" in session.of(SendRichMessage)[-1].rich_message.html
    await feed(message(USER, USER, "/a"))
    assert "только владельцу" in [m.text for m in session.of(SendMessage) if m.chat_id == USER][-1]
    app.perms.owner_ids = frozenset()
    await feed(message(OWNER, OWNER, "/a"))
    assert "Панель создателя" in session.of(SendRichMessage)[-1].rich_message.html


async def test_user_menu_sections_open_real_flows(world):
    session, _app, feed, message = world
    await feed(message(USER, USER, "Мой профиль"))
    profile = [m for m in session.of(SendRichMessage) if m.chat_id == USER][-1]
    assert "Баланс Luna" in profile.rich_message.html
    assert "Регистрация" in profile.rich_message.html

    await feed(message(USER, USER, "Купить Luna"))
    store = [m for m in session.of(SendRichMessage) if m.chat_id == USER][-1]
    assert "Telegram Stars" in store.rich_message.html
    assert "luna:buy" in _datas(store.reply_markup)

    await feed(message(USER, USER, "Мультибот"))
    bots = [m for m in session.of(SendRichMessage) if m.chat_id == USER][-1]
    assert "Мультиботы" in bots.rich_message.html
    assert "mb:new" in _datas(bots.reply_markup)

    await feed(message(USER, USER, "/помощь"))
    assert any("Кратко" in m.rich_message.html for m in session.of(SendRichMessage) if m.chat_id == USER)


async def test_developer_user_search_is_owner_only_and_shows_real_records(world):
    session, app, feed, _message = world
    from .test_moderation import OWNER

    await app.repo.mark_started(USER, "Иван", "ivan_test")

    await feed(_cb(OWNER, "ow:users"))
    listing = session.of(EditMessageText)[-1]
    assert "Пользователи" in listing.rich_message.html
    assert f"ow:usr:{USER}" in _datas(listing.reply_markup)

    await feed(_cb(OWNER, f"ow:usr:{USER}"))
    detail = session.of(EditMessageText)[-1]
    assert str(USER) in detail.rich_message.html
    assert "@ivan_test" in detail.rich_message.html
    assert "Последние нарушения" in detail.rich_message.html

    await feed(_cb(USER, "ow:users"))
    assert any(
        "только владельцу основного бота" in item.text for item in session.of(AnswerCallbackQuery) if item.show_alert
    )


async def test_developer_user_search_filters_by_username(world):
    session, app, feed, message = world
    from .test_moderation import OWNER

    await app.repo.mark_started(USER, "Иван", "ivan_test")
    await feed(_cb(OWNER, "ow:users:search"))
    await feed(message(OWNER, OWNER, "ivan"))
    result = session.of(SendRichMessage)[-1]
    assert "Результаты поиска · 1" in result.rich_message.html
    assert f"ow:usr:{USER}" in _datas(result.reply_markup)


async def test_deep_link_opens_panel_after_rights_check(world):
    session, _app, feed, message = world
    await feed(message(ADMIN, ADMIN, f"/start a_{GROUP}"))
    assert "Группа" in session.of(SendRichMessage)[-1].rich_message.html
    await feed(message(USER, USER, f"/start a_{GROUP}"))
    assert "доступны только" in [m.text for m in session.of(SendMessage) if m.chat_id == USER][-1]


def test_main_menu_is_exactly_five_sections_in_order():
    from bot import keyboards as kb
    from bot import navigation as nav

    rows = kb.main_menu().keyboard
    labels = [button.text for row in rows for button in row]
    assert labels == ["Мои группы", "Мультибот", "Профиль", "Купить Luna", "Помощь"]
    assert tuple(labels) == nav.MAIN_LABELS
    assert len(labels) == 5


def test_primary_inline_screens_fit_mobile_button_limits():
    from types import SimpleNamespace

    from bot import keyboards as kb

    bot = SimpleNamespace(id=1, is_active=True)
    assert sum(len(row) for row in kb.owner_home_kb().inline_keyboard) == 6
    bot_panel = kb.bot_panel_kb(bot).inline_keyboard
    assert sum(len(row) for row in bot_panel) <= 7
    assert all(button.text not in {"Команды", "Группы"} for row in bot_panel for button in row)
    assert sum(len(row) for row in kb.bot_settings_kb(bot).inline_keyboard) <= 7
    assert sum(len(row) for row in kb.luna_menu().inline_keyboard) <= 7
    assert sum(len(row) for row in kb.me_menu(True).inline_keyboard) <= 7
    help_rows = kb.help_links("https://telegra.ph/x", "b").inline_keyboard
    assert sum(map(len, help_rows)) <= 12
    assert all(1 <= len(row) <= 2 for row in help_rows)


def test_command_registry_has_no_duplicate_names_or_aliases():
    from bot.commands import COMMANDS

    seen: set[str] = set()
    for spec in COMMANDS:
        names = {spec.name, *spec.aliases}
        assert not (names & seen), f"дубль команды/алиаса: {names & seen}"
        seen |= names
    private = {c.name for c in COMMANDS if c.owner_only is False and c.scope in ("private", "all")}
    assert "a" not in private and "admin" not in private and "backup" not in private


async def test_profile_rich_shows_activity_and_clickable_nick(world):
    session, _app, feed, message = world
    await feed(message(GROUP, USER, "привет"))
    await feed(message(USER, USER, "/me"))
    card = session.of(SendRichMessage)[-1]
    html = card.rich_message.html
    assert f"tg://user?id={USER}" in html
    assert "<table" not in html
    assert "<p>" in html and "⚔️ Дуэль:" in html
    assert "Баланс Luna" in html
    assert "Ранг" not in html
    assert "Регистрация" in html
    assert "Последний актив" in html
    assert "Актив (д•н•м•все)" in html
    assert "1 | 1 | 1 | 1" in html


async def test_overview_has_only_back_and_next_uses_forward_arrow(world):
    session, _app, feed, _message = world
    from types import SimpleNamespace

    from aiogram.methods import EditMessageText

    from bot import emoji as ce
    from bot import keyboards as kb

    await feed(_cb(ADMIN, f"pa:{GROUP}:stats"))
    host = session.of(EditMessageText)[-1]
    buttons = [b for row in host.reply_markup.inline_keyboard for b in row]
    assert [b.text for b in buttons] == ["Назад"]
    assert ce.NEXT.char == "➡️"
    for markup in (
        kb.help_section_kb(None, "start"),
        kb.help_results_kb(0, 2),
        kb.owner_groups_kb([SimpleNamespace(title=f"g{i}", chat_id=i) for i in range(9)], 0),
    ):
        nxt = [b for row in markup.inline_keyboard for b in row if b.text.startswith("Далее")]
        assert nxt and all(b.icon_custom_emoji_id == ce.NEXT.id for b in nxt)
