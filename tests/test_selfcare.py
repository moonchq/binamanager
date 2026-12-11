"""Владелец бота — обычный участник в группах, но сам себе снимает мут, бан,
варны и меняет ранг (в группе ответом на своё сообщение или в личке: /me)."""

from __future__ import annotations

from aiogram.methods import AnswerCallbackQuery, BanChatMember, EditMessageText, RestrictChatMember, SendMessage, \
    SendRichMessage, UnbanChatMember

from bot import texts
from bot.handlers.common import admin_groups
from bot.services.ranks import Rank

from . import test_e2e
from .test_buttons import _cb, _private
from .test_e2e import ADMIN, GROUP, USER
from .test_moderation import OWNER, _group_msg, _victim_message

world = test_e2e.world
LOG = -100777


def _owner_msg(mid: int = 100):
    return _victim_message(mid=mid, user_id=OWNER)


async def test_bot_owner_is_ordinary_member(world):
    session, app, feed, message = world
    app.perms.owner_ids = frozenset({OWNER})
    assert not await app.perms.is_admin(GROUP, OWNER, fresh=True)
    assert await app.ranks.of(GROUP, OWNER, fresh=True) == Rank.NONE
    assert await admin_groups(app, OWNER) == []
    # Не может наказывать без ранга…
    await feed(_group_msg(OWNER, "мут 5м", 300, reply=_victim_message()))
    assert not [r for r in session.of(RestrictChatMember) if r.user_id == USER and not r.permissions.can_send_messages]
    # …а его наказать можно.
    await feed(_group_msg(ADMIN, "бан спам", 301, reply=_owner_msg()))
    assert [b.user_id for b in session.of(BanChatMember)] == [OWNER]


async def test_self_service_in_group(world):
    session, app, feed, message = world
    app.perms.owner_ids = frozenset({OWNER})
    await feed(_group_msg(ADMIN, "пред", 310, reply=_owner_msg()))
    assert len(await app.repo.active_warns(GROUP, OWNER, app.repo.now())) == 1
    await feed(_group_msg(OWNER, "снять пред", 311, reply=_owner_msg(312)))
    assert await app.repo.active_warns(GROUP, OWNER, app.repo.now()) == []

    await feed(_group_msg(OWNER, "повысить зам", 313, reply=_owner_msg(314)))
    assert await app.ranks.of(GROUP, OWNER, fresh=True) == Rank.DEPUTY
    # Владелец группы понижает обратно.
    await feed(_group_msg(ADMIN, "снять ранг", 315, reply=_owner_msg()))
    assert await app.ranks.of(GROUP, OWNER, fresh=True) == Rank.NONE
    # На других самообслуживание не действует.
    await feed(_group_msg(OWNER, "повысить 2", 316, reply=_victim_message()))
    assert await app.ranks.of(GROUP, USER, fresh=True) == Rank.NONE


async def test_self_service_in_dm(world):
    session, app, feed, message = world
    app.perms.owner_ids = frozenset({OWNER})
    await app.repo.update_group(GROUP, log_chat_id=LOG)
    await feed(_group_msg(ADMIN, "мут 1ч", 320, reply=_owner_msg()))
    await feed(_group_msg(ADMIN, "пред", 321, reply=_owner_msg()))
    assert [m.user_id for m in await app.repo.active_mutes(GROUP)] == [OWNER]

    await feed(_private(OWNER, text="/me"))
    cabinet = [m for m in session.of(SendRichMessage) if m.chat_id == OWNER][-1]
    assert "Групп с доступом" in cabinet.rich_message.html
    datas = [b.callback_data for row in cabinet.reply_markup.inline_keyboard for b in row]
    assert "me" in datas  # самообслуживание владельца

    await feed(_cb(OWNER, "me"))
    await feed(_cb(OWNER, f"me:{GROUP}"))
    card = [m for m in session.of(EditMessageText)][-1]
    assert "Мут: <b>да</b>" in (card.text or card.rich_message.html) and "1/3" in (card.text or card.rich_message.html)
    datas = [b.callback_data for row in card.reply_markup.inline_keyboard for b in row]
    assert f"me:{GROUP}:um" in datas and f"me:{GROUP}:uw" in datas and f"me:{GROUP}:ub" not in datas

    await feed(_cb(OWNER, f"me:{GROUP}:um"))
    assert await app.repo.active_mutes(GROUP) == []
    assert session.of(RestrictChatMember)[-1].permissions.can_send_messages
    await feed(_cb(OWNER, f"me:{GROUP}:uw"))
    assert await app.repo.active_warns(GROUP, OWNER, app.repo.now()) == []
    await feed(_cb(OWNER, f"me:{GROUP}:r4"))
    assert await app.ranks.of(GROUP, OWNER, fresh=True) == Rank.DEPUTY
    await feed(_cb(OWNER, f"me:{GROUP}:r0"))
    assert await app.ranks.of(GROUP, OWNER, fresh=True) == Rank.NONE

    await feed(_group_msg(ADMIN, "бан", 322, reply=_owner_msg()))
    await feed(_cb(OWNER, f"me:{GROUP}"))
    assert f"me:{GROUP}:ub" in [b.callback_data for row in session.of(EditMessageText)[-1].reply_markup.inline_keyboard
                                for b in row]
    await feed(_cb(OWNER, f"me:{GROUP}:ub"))
    assert session.of(UnbanChatMember)[-1].user_id == OWNER and await app.repo.active_bans(GROUP) == []

    journal = [m.text for m in session.of(SendMessage) if m.chat_id == LOG]
    journal += [m.rich_message.html for m in session.of(SendRichMessage) if m.chat_id == LOG]
    assert sum(texts.SELF_NOTE in t for t in journal) == 5


async def test_others_cannot_use_self_service(world):
    session, app, feed, message = world
    app.perms.owner_ids = frozenset({OWNER})
    await app.repo.set_rank(GROUP, USER, Rank.NONE, ADMIN)
    await feed(_cb(USER, f"me:{GROUP}:r4"))
    assert texts.SELF_ONLY_OWNER in [a.text for a in session.of(AnswerCallbackQuery) if a.show_alert]
    assert await app.ranks.of(GROUP, USER, fresh=True) == Rank.NONE


async def test_setup_hints_owner_to_take_rank(world):
    session, app, feed, message = world
    app.perms.owner_ids = frozenset({OWNER})
    session.statuses[(GROUP, OWNER)] = "administrator"  # админ Telegram, но не создатель
    assert await app.ranks.of(GROUP, OWNER, fresh=True) == Rank.ADMIN
    await feed(_private(OWNER, text="/setup"))
    assert texts.SELF_SETUP_HINT in [m.text for m in session.of(SendMessage) if m.chat_id == OWNER]
    await feed(_cb(OWNER, f"me:{GROUP}:r3"))
    assert await admin_groups(app, OWNER) == []  # главному админу настройки недоступны
    await feed(_cb(OWNER, f"me:{GROUP}:r4"))
    assert [g.chat_id for g in await admin_groups(app, OWNER)] == [GROUP]


async def test_admin_menu_with_stats(world):
    session, app, feed, message = world
    app.perms.owner_ids = frozenset({OWNER})
    await app.repo.add_punishment(GROUP, USER, "ad", "реклама")
    await feed(_private(OWNER, text="/admin"))
    menu = [m for m in session.of(SendRichMessage) if m.chat_id == OWNER][-1]
    html = menu.rich_message.html
    assert "Владелец бота" in html and "<tr><td>Групп подключено</td><td>1</td></tr>" in html
    assert "<tr><td>Рекламы удалено</td><td>1</td></tr>" in html
    datas = [b.callback_data for row in menu.reply_markup.inline_keyboard for b in row]
    assert datas == ["ad:menu", "me", "ad:backup"]
    # Чужой не откроет.
    await feed(_cb(USER, "ad:menu"))
    assert texts.SELF_ONLY_OWNER in [a.text for a in session.of(AnswerCallbackQuery) if a.show_alert]


async def test_owner_menu_button_and_group_link_in_me(world):
    session, app, feed, message = world
    from bot import keyboards as kb
    assert kb.BTN_ADMIN not in str(kb.main_menu(True)) and kb.BTN_ADMIN not in str(kb.main_menu(False))
    app.perms.owner_ids = frozenset({OWNER})
    await feed(_private(OWNER, text="/me"))
    cabinet = [m for m in session.of(SendRichMessage) if m.chat_id == OWNER][-1]
    assert "владелец бота" in cabinet.rich_message.html
    await feed(_cb(OWNER, "me"))
    await feed(_cb(OWNER, f"me:{GROUP}"))
    card = [m for m in session.of(EditMessageText)][-1]
    urls = [b.url for row in card.reply_markup.inline_keyboard for b in row if b.url]
    link = (await app.repo.get_group(GROUP)).invite_link
    assert link and link in urls
