"""«доступ» — свои права группы: «доступ бан 5», «доступ бан сброс», «доступ сброс»."""

from __future__ import annotations

from aiogram.methods import BanChatMember, SendMessage, SendRichMessage

from bot.services.ranks import Rank

from . import test_e2e
from .test_e2e import ADMIN, GROUP, USER
from .test_moderation import _group_msg, _victim_message

world = test_e2e.world
DEPUTY, HEAD = 31, 32


def _texts(session) -> list[str]:
    out = []
    for c in session.calls:
        if isinstance(c, SendMessage) and c.chat_id == GROUP:
            out.append(c.text)
        elif isinstance(c, SendRichMessage) and c.chat_id == GROUP:
            out.append(c.rich_message.html)
    return out


async def _ranks(app):
    await app.repo.set_rank(GROUP, DEPUTY, Rank.DEPUTY, ADMIN, name="Зам")
    await app.repo.set_rank(GROUP, HEAD, Rank.HEAD, ADMIN, name="Глав")


async def test_owner_restricts_ban_to_owner(world):
    session, app, feed, _message = world
    await _ranks(app)
    await feed(_group_msg(ADMIN, "доступ бан 5", 700))
    assert "Бан и разбан — теперь с ранга 5" in _texts(session)[-1]
    assert await app.ranks.required(GROUP, "ban") == Rank.OWNER
    assert await app.ranks.required(GROUP, "unban") == Rank.OWNER
    # Заместитель больше не банит, владелец — да.
    await feed(_group_msg(DEPUTY, "бан", 701, reply=_victim_message()))
    assert not session.of(BanChatMember)
    await feed(_group_msg(ADMIN, "бан", 702, reply=_victim_message()))
    assert [b.user_id for b in session.of(BanChatMember)] == [USER]
    # Заместитель не может вернуть то, что владелец закрыл на 5.
    await feed(_group_msg(DEPUTY, "доступ бан 2", 703))
    assert await app.ranks.required(GROUP, "ban") == Rank.OWNER


async def test_open_amnesty_and_reset(world):
    session, app, feed, _message = world
    await _ranks(app)
    assert await app.ranks.required(GROUP, "amnesty") == Rank.HEAD
    await feed(_group_msg(DEPUTY, "доступ амнистия 4", 710))
    assert await app.ranks.required(GROUP, "amnesty") == Rank.DEPUTY
    await feed(_group_msg(DEPUTY, "доступ мут 5", 711))  # выше своего — нельзя
    assert await app.ranks.required(GROUP, "mute") == Rank.MODERATOR
    await feed(_group_msg(DEPUTY, "доступ снять пред 2", 712))  # алиас команды тоже понимает
    assert await app.ranks.required(GROUP, "warn") == Rank.ADMIN
    await feed(_group_msg(DEPUTY, "доступ амнистия сброс", 713))
    assert await app.ranks.required(GROUP, "amnesty") == Rank.HEAD
    from aiogram.methods import SendMessage

    from .test_buttons import _cb

    await feed(_group_msg(DEPUTY, "доступ сброс", 714))
    assert await app.ranks.overrides(GROUP)
    data = session.of(SendMessage)[-1].reply_markup.inline_keyboard[0][0].callback_data
    await feed(_cb(DEPUTY, data, GROUP, "supergroup"))
    assert await app.ranks.overrides(GROUP) == {}


async def test_head_cannot_change_but_sees_table(world):
    session, app, feed, _message = world
    await _ranks(app)
    await feed(_group_msg(HEAD, "доступ", 720))
    assert "Права в группе" in _texts(session)[-1] and "Мут и размут — 1" in _texts(session)[-1]
    await feed(_group_msg(HEAD, "доступ мут 2", 721))
    assert await app.ranks.overrides(GROUP) == {}
    # Владелец может отдать «доступ» главному админу.
    await feed(_group_msg(ADMIN, "доступ доступ 3", 722))
    await feed(_group_msg(HEAD, "доступ мут 2", 723))
    assert await app.ranks.required(GROUP, "mute") == Rank.ADMIN


async def test_settings_follow_perms(world):
    _session, app, feed, _message = world
    await _ranks(app)
    assert not await app.ranks.allowed(GROUP, HEAD, "settings")
    await feed(_group_msg(ADMIN, "доступ настройки 3", 730))
    assert await app.ranks.allowed(GROUP, HEAD, "settings")


async def test_regular_member_word_is_ignored(world):
    _session, app, feed, _message = world
    await feed(_group_msg(USER, "доступ бан 1", 740))
    assert await app.ranks.overrides(GROUP) == {}


async def test_old_word_is_ignored(world):
    """«пд» больше не команда: в играх так часто пишут."""
    session, app, feed, _message = world
    await feed(_group_msg(ADMIN, "пд бан 5", 750))
    await feed(_group_msg(ADMIN, "пд", 751))
    assert await app.ranks.required(GROUP, "ban") != Rank.OWNER
    assert not any("ранга" in t for t in _texts(session))
