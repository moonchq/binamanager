"""/all, «алл», «все сюда» — упомянуть всех, кто писал в группе."""

from __future__ import annotations

from aiogram.methods import SendMessage, SendRichMessage

from bot.handlers import mention_all
from bot.handlers.mention_all import _parse, _parse_optout_alias

from . import test_e2e
from .test_e2e import ADMIN, CHANNEL, GROUP, USER
from .test_moderation import _group_msg

world = test_e2e.world


def _texts(session) -> list[str]:
    out = []
    for c in session.calls:
        if isinstance(c, SendMessage) and c.chat_id == GROUP:
            out.append(c.text)
        elif isinstance(c, SendRichMessage) and c.chat_id == GROUP:
            out.append(c.rich_message.html)
    return out


def test_parse():
    assert _parse("/all", "bot") == "" and _parse("алл собрание в 8", "bot") == "собрание в 8"
    assert _parse("@all", "bot") == "" and _parse("Все сюда! срочно", "bot") == "срочно"
    assert _parse("/all@other", "bot") is None and _parse("всем привет", "bot") is None
    assert _parse_optout_alias("/off", "bot") == "off"
    assert _parse_optout_alias("анрег", "bot") == "off"
    assert _parse_optout_alias("офф!", "bot") == "off"
    assert _parse_optout_alias("/on", "bot") == "on"
    assert _parse_optout_alias("он", "bot") is None
    assert _parse_optout_alias("/off@other", "bot") is None


async def test_all_mentions_who_wrote(world):
    session, _app, feed, _message = world
    mention_all._paused._data.clear()
    people = list(range(500, 512))
    for uid in people:
        session.statuses[(CHANNEL, uid)] = "member"
        await feed(_group_msg(uid, "привет", uid))
    await feed(_group_msg(ADMIN, "/all собрание", 900))
    sent = "\n".join(_texts(session))
    assert "зовёт всех</b>: собрание" in sent
    assert all(f"tg://user?id={uid}" in sent for uid in people)
    assert f"tg://user?id={ADMIN}" in sent.split("зовёт")[0]  # сам позвавший — только в заголовке
    # Пауза: повтор сразу — отказ.
    n = len(_texts(session))
    await feed(_group_msg(ADMIN, "алл", 901))
    assert len([t for t in _texts(session)[n:] if "зовёт всех" in t]) == 0


async def test_left_member_is_not_called(world):
    session, app, feed, _message = world
    mention_all._paused._data.clear()
    await app.repo.note_member(GROUP, 600, "Ушёл")
    await app.repo.note_member(GROUP, 601, "Остался")
    await app.repo.forget_member(GROUP, 600)
    await feed(_group_msg(ADMIN, "все сюда", 910))
    sent = "\n".join(_texts(session))
    assert "id=601" in sent and "id=600" not in sent


async def test_member_cannot_and_perms_can_open(world):
    session, app, feed, _message = world
    mention_all._paused._data.clear()
    await app.repo.note_member(GROUP, 601, "Кто-то")
    await feed(_group_msg(USER, "/all", 920))
    assert not any("зовёт всех" in t for t in _texts(session))
    await feed(_group_msg(ADMIN, "доступ все 1", 921))  # модераторы тоже могут
    from bot.services.ranks import Rank

    assert await app.ranks.required(GROUP, "all") == Rank.MODERATOR
