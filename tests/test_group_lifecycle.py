"""Подключение группы только владельцем, удаление группы с подтверждением,
удаление данных, когда бота убрали из группы."""

from __future__ import annotations

import datetime as dt

from aiogram.methods import AnswerCallbackQuery, EditMessageText, LeaveChat, SendMessage
from aiogram.types import Chat, ChatMemberLeft, ChatMemberMember, ChatMemberUpdated, ChatShared, User

from bot import keyboards as kbm
from bot import texts
from bot.services.ranks import Rank

from . import test_e2e
from .test_buttons import GROUP2, _bot_added, _cb, _private
from .test_e2e import ADMIN, BOT_ID, GROUP, USER

world = test_e2e.world
HELPER = 77  # администратор Telegram, но не владелец


def _bot_removed(chat_id: int, chat_type: str = "supergroup") -> dict:
    bot_user = User(id=BOT_ID, is_bot=True, first_name="bot")
    return {
        "my_chat_member": ChatMemberUpdated(
            chat=Chat(id=chat_id, type=chat_type, title="Группа"),
            from_user=User(id=ADMIN, is_bot=False, first_name="a"),
            date=dt.datetime.now(),
            old_chat_member=ChatMemberMember(user=bot_user),
            new_chat_member=ChatMemberLeft(user=bot_user),
        )
    }


def _alerts(session) -> list[str]:
    return [a.text for a in session.of(AnswerCallbackQuery) if a.show_alert]


def _edited(session) -> str:
    last = session.of(EditMessageText)[-1]
    return last.text or last.rich_message.html


async def test_bot_added_by_admin_asks_owner(world):
    session, app, feed, _message = world
    session.statuses.update(
        {(GROUP2, ADMIN): "creator", (GROUP2, HELPER): "administrator", (GROUP2, BOT_ID): "administrator"}
    )
    await feed(_bot_added(GROUP2, HELPER))
    assert await app.repo.get_group(GROUP2) is None
    ask = session.of(SendMessage)[-1]
    assert f"tg://user?id={ADMIN}" in ask.text and "только её владелец" in ask.text

    await feed(_cb(HELPER, f"gs:{GROUP2}", chat_id=GROUP2, chat_type="supergroup"))
    assert await app.repo.get_group(GROUP2) is None
    assert texts.CONNECT_OWNER_ONLY in _alerts(session)

    await feed(_cb(ADMIN, f"gs:{GROUP2}", chat_id=GROUP2, chat_type="supergroup"))
    group = await app.repo.get_group(GROUP2)
    assert group is not None
    assert group.bot_added_by == HELPER and group.bot_added_by_name == "u"


async def test_setup_by_admin_in_new_group_asks_owner(world):
    session, app, feed, message = world
    session.statuses.update(
        {(GROUP2, ADMIN): "creator", (GROUP2, HELPER): "administrator", (GROUP2, BOT_ID): "administrator"}
    )
    await feed(message(GROUP2, HELPER, "/setup"))
    assert await app.repo.get_group(GROUP2) is None
    assert session.of(SendMessage)[-1].reply_markup.inline_keyboard[0][0].callback_data == f"gs:{GROUP2}"


async def test_picker_by_admin_needs_owner(world):
    session, app, feed, _message = world
    session.statuses.update(
        {(GROUP2, ADMIN): "creator", (GROUP2, HELPER): "administrator", (GROUP2, BOT_ID): "administrator"}
    )
    await feed(_private(HELPER, chat_shared=ChatShared(request_id=kbm.REQ_CONNECT_GROUP, chat_id=GROUP2, title="X")))
    assert await app.repo.get_group(GROUP2) is None
    assert session.of(SendMessage)[-1].text == texts.CONNECT_ASKED_OWNER


async def test_delete_group_needs_owner_and_confirmation(world):
    session, app, feed, _message = world
    await app.repo.set_rank(GROUP, USER, Rank.DEPUTY, ADMIN, name="Зам")
    await feed(_cb(USER, f"pa:{GROUP}:drop"))
    assert texts.DROP_OWNER_ONLY in _alerts(session)
    await feed(_cb(USER, f"pa:{GROUP}:dropy"))
    assert await app.repo.get_group(GROUP) is not None

    await feed(_cb(ADMIN, f"pa:{GROUP}:drop"))  # спрашивает
    assert "Удалить группу" in _edited(session) and await app.repo.get_group(GROUP) is not None
    assert not session.of(LeaveChat)

    confirm = session.of(EditMessageText)[-1].reply_markup.inline_keyboard[0][0].callback_data
    await feed(_cb(ADMIN, f"pa:{GROUP}:dropy"))
    assert not session.of(LeaveChat)
    await feed(_cb(ADMIN, confirm))  # подтвердил
    assert await app.repo.get_group(GROUP) is None
    assert await app.repo.list_resources(GROUP) == []
    assert await app.repo.get_rank(GROUP, USER) is None
    assert [m.chat_id for m in session.of(LeaveChat)] == [GROUP]
    assert "удалена" in _edited(session)

    await feed(_bot_removed(GROUP))  # событие о выходе бота — ничего не ломает
    assert await app.repo.get_group(GROUP) is None


async def test_panel_has_delete_button(world):
    session, _app, feed, _message = world
    await feed(_cb(ADMIN, f"pn:{GROUP}"))
    edit = session.of(EditMessageText)[-1]
    data = [b.callback_data for row in edit.reply_markup.inline_keyboard for b in row]
    assert f"pa:{GROUP}:settings" in data
    await feed(_cb(ADMIN, f"pa:{GROUP}:settings"))
    data = [b.callback_data for row in session.of(EditMessageText)[-1].reply_markup.inline_keyboard for b in row]
    assert f"pa:{GROUP}:drop" in data


async def test_bot_removed_deletes_group_data(world):
    _session, app, feed, _message = world
    await app.repo.add_ban(GROUP, USER, "Иван", 0)
    await feed(_bot_removed(GROUP))
    assert await app.repo.get_group(GROUP) is None
    assert await app.repo.active_bans(GROUP) == []
    assert await app.repo.list_resources(GROUP) == []


async def test_basic_group_upgrade_moves_data_instead_of_deleting(world):
    session, app, feed, _message = world
    old, new = -555, -1005550
    await app.repo.register_group(old, "Обычная")
    session.migrated[old] = new
    await feed(_bot_removed(old, chat_type="group"))
    assert await app.repo.get_group(old) is None
    assert (await app.repo.get_group(new)).title == "Обычная"


async def test_personal_bot_tracks_membership_without_deleting_group_settings(world):
    _, app, feed, _ = world
    app.main_bot_id = BOT_ID + 1
    bot = await app.repo.create_personal_bot(USER, "test", "Personal", "personal_bot", "opaque", BOT_ID)
    await app.repo.update_group(GROUP, owner_bot_id=BOT_ID, rules_text="Сохранить правила")
    await feed(_bot_added(GROUP, ADMIN))
    await feed(_bot_added(GROUP2, HELPER))
    assert {row.group_id for row in await app.repo.list_bot_groups(bot.id)} == {GROUP, GROUP2}

    await feed(_bot_removed(GROUP))
    assert [row.group_id for row in await app.repo.list_bot_groups(bot.id)] == [GROUP2]
    assert (await app.repo.get_group(GROUP)).rules_text == "Сохранить правила"

    await feed(_bot_added(GROUP, ADMIN))
    assert {row.group_id for row in await app.repo.list_bot_groups(bot.id)} == {GROUP, GROUP2}
    assert (await app.repo.get_group(GROUP)).rules_text == "Сохранить правила"
