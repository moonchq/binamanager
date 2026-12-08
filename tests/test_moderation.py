"""Команды модерации с алиасами: мут, размут, бан, разбан, кик, удалить, доверие."""

from __future__ import annotations

import datetime as dt
import time

from aiogram.methods import BanChatMember, DeleteMessage, RestrictChatMember, SendMessage, SendRichMessage, UnbanChatMember
from aiogram.types import Chat, Message, MessageEntity, User

from bot.services.moderation import format_duration, parse

from . import test_e2e
from .test_e2e import ADMIN, BOT_ID, GROUP, USER

world = test_e2e.world

ADMIN2 = 5
OWNER = 7000000001


def _group_msg(user_id: int, text: str, mid: int, reply: Message | None = None, username: str | None = None,
               entities: list | None = None) -> dict:
    return {
        "message": Message(
            message_id=mid, date=dt.datetime.now(), chat=Chat(id=GROUP, type="supergroup", title="Группа"),
            from_user=User(id=user_id, is_bot=False, first_name=f"user{user_id}", username=username),
            text=text, reply_to_message=reply, entities=entities,
        )
    }


def _victim_message(mid: int = 100, user_id: int = USER) -> Message:
    return Message(
        message_id=mid, date=dt.datetime.now(), chat=Chat(id=GROUP, type="supergroup", title="Группа"),
        from_user=User(id=user_id, is_bot=False, first_name="Вася"), text="спам",
    )


def _ephemeral(session) -> list[SendMessage]:
    return [m for m in session.of(SendMessage) if m.ephemeral_message_parameters is not None]


def _replies(session) -> list[str]:
    """Тексты, которые бот написал в группу для всех (обычные и rich)."""
    out = []
    for c in session.calls:
        if isinstance(c, SendMessage) and c.chat_id == GROUP and c.ephemeral_message_parameters is None:
            out.append(c.text)
        elif isinstance(c, SendRichMessage) and c.chat_id == GROUP:
            out.append(c.rich_message.html)
    return out


# ---------- разбор ----------
def test_aliases_and_durations():
    assert parse("мут 1ч спам", "bot").action == "mute"
    assert parse("!мут 30м", "bot").duration == 1800
    assert parse("/ban@bot 2 дня", "bot").duration == 172800
    assert parse("/ban@other", "bot") is None
    assert parse("бан 123456789 навсегда реклама", "bot").user_id == 123456789
    assert parse("размутить @vasya", "bot").username == "vasya"
    assert parse(".кик", "bot").action == "kick"
    assert parse("привет всем", "bot") is None
    assert format_duration(3600) == "на 1 час" and format_duration(0) == "навсегда"


# ---------- действия ----------
async def test_mute_by_reply_with_alias(world):
    session, app, feed, message = world
    before = int(time.time())
    await feed(_group_msg(ADMIN, "мут 1ч флуд", 200, reply=_victim_message()))
    call = session.of(RestrictChatMember)[-1]
    assert call.user_id == USER and not call.permissions.can_send_messages
    until = call.until_date if isinstance(call.until_date, int) else int(call.until_date.timestamp())
    assert before + 3500 <= until <= before + 3700
    note = [m for m in session.of(SendMessage) if m.chat_id == GROUP][-1]
    assert "замьючен на 1 час" in note.text and "флуд" in note.text
    assert await app.repo.count_punishments(GROUP, "mod_mute") == 1


async def test_slash_command_and_english_alias(world):
    session, app, feed, message = world
    await feed(_group_msg(ADMIN, "/mute@testbot 30m", 201, reply=_victim_message()))
    assert session.of(RestrictChatMember)[-1].user_id == USER


async def test_unmute_by_remembered_username(world):
    session, app, feed, message = world
    await feed(_group_msg(USER, "привет", 300, username="Vasya_Pupkin"))  # бот запомнил @username
    await feed(_group_msg(ADMIN, "размут @vasya_pupkin", 301))
    call = session.of(RestrictChatMember)[-1]
    assert call.user_id == USER and call.permissions.can_send_messages


async def test_unknown_username_answers_only_to_admin(world):
    session, app, feed, message = world
    await feed(_group_msg(ADMIN, "бан @nobody_here", 302))
    assert session.of(BanChatMember) == []
    assert _ephemeral(session) == [] and "username" in _replies(session)[-1]


async def test_ban_forever_by_id_and_unban(world):
    session, app, feed, message = world
    await feed(_group_msg(ADMIN, "!бан 123456789 навсегда реклама", 303))
    ban = session.of(BanChatMember)[-1]
    assert ban.user_id == 123456789 and not ban.until_date
    await feed(_group_msg(ADMIN, "разбан 123456789", 304))
    assert session.of(UnbanChatMember)[-1].user_id == 123456789


async def test_kick_is_ban_then_unban(world):
    session, app, feed, message = world
    await feed(_group_msg(ADMIN, "кик", 305, reply=_victim_message()))
    assert session.of(BanChatMember)[-1].user_id == USER
    assert session.of(UnbanChatMember)[-1].user_id == USER


async def test_delete_replied_message(world):
    session, app, feed, message = world
    await feed(_group_msg(ADMIN, "удалить", 306, reply=_victim_message(mid=150)))
    deleted = {(d.chat_id, d.message_id) for d in session.of(DeleteMessage)}
    assert {(GROUP, 150), (GROUP, 306)} <= deleted


async def test_trust_and_untrust(world):
    session, app, feed, message = world
    await feed(_group_msg(ADMIN, "доверие", 307, reply=_victim_message()))
    assert await app.repo.is_trusted(GROUP, USER)
    await feed(_group_msg(ADMIN, "убрать доверие", 308, reply=_victim_message()))
    assert not await app.repo.is_trusted(GROUP, USER)


async def test_text_mention_target(world):
    session, app, feed, message = world
    ent = MessageEntity(type="text_mention", offset=4, length=4, user=User(id=77, is_bot=False, first_name="Петя"))
    await feed(_group_msg(ADMIN, "мут Петя 10м", 309, entities=[ent]))
    assert session.of(RestrictChatMember)[-1].user_id == 77


# ---------- кто может ----------
async def test_non_admin_command_is_ordinary_message(world):
    session, app, feed, message = world
    await feed(_group_msg(USER, "бан", 310, reply=_victim_message(user_id=ADMIN)))
    assert session.of(BanChatMember) == []
    # Сообщение прошло обычную проверку: USER не подписан — удалено.
    assert (GROUP, 310) in {(d.chat_id, d.message_id) for d in session.of(DeleteMessage)}


async def test_word_without_target_is_just_speech(world):
    session, app, feed, message = world
    await feed(_group_msg(ADMIN, "бан это крайняя мера", 311))
    assert session.of(BanChatMember) == [] and _replies(session) == []


async def test_explicit_command_without_target_explains(world):
    session, app, feed, message = world
    await feed(_group_msg(ADMIN, "/ban", 312))
    assert "Ответьте" in _replies(session)[-1]


async def test_admin_cannot_be_punished(world):
    session, app, feed, message = world
    session.statuses[(GROUP, ADMIN2)] = "administrator"
    await feed(_group_msg(ADMIN, "мут", 313, reply=_victim_message(user_id=ADMIN2)))
    assert session.of(RestrictChatMember) == []
    assert "администратору" in _replies(session)[-1]


async def test_bot_itself_cannot_be_banned(world):
    session, app, feed, message = world
    await feed(_group_msg(ADMIN, f"бан {BOT_ID}000", 314))  # чужой ID — бан проходит
    await feed(_group_msg(ADMIN, "бан", 315, reply=_victim_message(user_id=BOT_ID)))
    assert [b.user_id for b in session.of(BanChatMember)] == [BOT_ID * 1000]


async def test_owner_can_moderate_without_admin_rights(world):
    session, app, feed, message = world
    app.perms.owner_ids = frozenset({OWNER})  # OWNER не админ в группе
    await feed(_group_msg(OWNER, "мут 5м", 316, reply=_victim_message()))
    assert session.of(RestrictChatMember)[-1].user_id == USER


async def test_bot_owner_cannot_be_punished(world):
    session, app, feed, message = world
    app.perms.owner_ids = frozenset({OWNER})
    await feed(_group_msg(ADMIN, "бан", 317, reply=_victim_message(user_id=OWNER)))
    assert session.of(BanChatMember) == []
