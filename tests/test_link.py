"""«ссылка» / «чат ссылка» — ссылка на группу; ответом — бот сам шлёт её человеку в личку."""

from __future__ import annotations

import datetime as dt

from aiogram.methods import CreateChatInviteLink, SendMessage, SendRichMessage
from aiogram.types import Chat, Message, User

from . import test_e2e
from .test_e2e import ADMIN, GROUP, USER
from .test_moderation import _group_msg, _victim_message

world = test_e2e.world


def _texts(session, chat: int) -> list[str]:
    out = []
    for c in session.calls:
        if isinstance(c, SendMessage) and c.chat_id == chat:
            out.append(c.text)
        elif isinstance(c, SendRichMessage) and c.chat_id == chat:
            out.append(c.rich_message.html)
    return out


async def test_unsubscribed_member_gets_no_link(world):
    session, _app, feed, _message = world
    await feed(_group_msg(USER, "ссылка", 499))
    assert not session.of(CreateChatInviteLink)


async def test_link_in_private_group_is_created_once(world):
    session, app, feed, _message = world
    session.statuses[(test_e2e.CHANNEL, USER)] = "member"
    await feed(_group_msg(USER, "ссылка", 500))
    links = session.of(CreateChatInviteLink)
    assert len(links) == 1 and links[0].member_limit is None and links[0].expire_date is None
    stored = (await app.repo.get_group(GROUP)).invite_link
    assert stored and stored in _texts(session, GROUP)[-1]
    # Участник — пауза на чат; админ — без паузы, ссылка та же.
    n = len(_texts(session, GROUP))
    await feed(_group_msg(USER, "ссылка?", 501))
    assert len(_texts(session, GROUP)) == n
    await feed(_group_msg(ADMIN, "чат ссылка", 502))
    assert stored in _texts(session, GROUP)[-1] and len(session.of(CreateChatInviteLink)) == 1


async def test_link_by_reply_goes_to_dm(world):
    session, app, feed, _message = world
    await app.repo.mark_started(USER)
    await feed(_group_msg(ADMIN, "ссылка", 510, reply=_victim_message()))
    assert (await app.repo.get_group(GROUP)).invite_link in _texts(session, USER)[-1]
    assert "отправил ссылку вам в личку" in _texts(session, GROUP)[-1]


async def test_link_by_reply_without_dm_is_posted_in_group(world):
    session, app, feed, _message = world
    await feed(_group_msg(ADMIN, "ссылка", 520, reply=_victim_message()))
    assert not _texts(session, USER)
    last = _texts(session, GROUP)[-1]
    assert f"tg://user?id={USER}" in last and (await app.repo.get_group(GROUP)).invite_link in last


async def test_public_group_link(world):
    session, _app, feed, _message = world
    msg = Message(
        message_id=530,
        date=dt.datetime.now(),
        chat=Chat(id=GROUP, type="supergroup", title="Группа", username="my_chat"),
        from_user=User(id=ADMIN, is_bot=False, first_name="Админ"),
        text="/link",
    )
    await feed({"message": msg})
    assert "https://t.me/my_chat" in _texts(session, GROUP)[-1]
    assert not session.of(CreateChatInviteLink)


async def test_link_word_inside_sentence_is_ignored(world):
    session, _app, feed, _message = world
    await feed(_group_msg(ADMIN, "скинь ссылка на видео", 540))
    assert not session.of(CreateChatInviteLink)
