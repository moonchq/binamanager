"""Новая навигация: /me, /a и переход в панель из группы."""

from __future__ import annotations

from aiogram.methods import SendMessage, SendRichMessage

from . import test_e2e
from .test_buttons import _cb, _private
from .test_e2e import ADMIN, GROUP, USER

world = test_e2e.world


def _datas(markup) -> list[str]:
    return [b.callback_data for row in markup.inline_keyboard for b in row]


async def test_me_is_personal_cabinet_for_everyone(world):
    session, app, feed, message = world
    await feed(message(USER, USER, "/me"))
    card = session.of(SendRichMessage)[-1]
    html = card.rich_message.html
    assert "Групп с доступом" in html
    datas = _datas(card.reply_markup)
    assert "me:profile" in datas and "pg" in datas and "me:help" in datas
    assert "ad:menu" not in datas  # чужие не видят владельческие кнопки


async def test_me_owner_sees_owner_tools(world):
    session, app, feed, message = world
    from .test_moderation import OWNER
    app.perms.owner_ids = frozenset({OWNER})
    await feed(message(OWNER, OWNER, "/me"))
    card = session.of(SendRichMessage)[-1]
    datas = _datas(card.reply_markup)
    assert "me" in datas and "ad:menu" in datas


async def test_a_in_group_opens_private_panel(world):
    session, app, feed, message = world
    await feed(message(GROUP, ADMIN, "/a"))
    sent = [m for m in session.of(SendMessage) if m.ephemeral_message_parameters]
    assert sent and f"start=a_{GROUP}" in sent[-1].reply_markup.inline_keyboard[0][0].url


async def test_a_in_group_denied_for_member(world):
    session, app, feed, message = world
    await feed(message(GROUP, USER, "/a"))
    assert not [m for m in session.of(SendMessage) if m.ephemeral_message_parameters]
    assert "доступны только" in [m.text for m in session.of(SendMessage) if m.chat_id == GROUP][-1]


async def test_a_in_private_opens_single_group_panel(world):
    session, app, feed, message = world
    await feed(message(ADMIN, ADMIN, "/a"))
    panel = session.of(SendRichMessage)[-1]
    assert "Группа" in panel.rich_message.html and "<table" in panel.rich_message.html


async def test_deep_link_opens_panel_after_rights_check(world):
    session, app, feed, message = world
    await feed(message(ADMIN, ADMIN, f"/start a_{GROUP}"))
    assert "Группа" in session.of(SendRichMessage)[-1].rich_message.html
    await feed(message(USER, USER, f"/start a_{GROUP}"))
    assert "доступны только" in [m.text for m in session.of(SendMessage) if m.chat_id == USER][-1]
