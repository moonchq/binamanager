"""«админы» — список состава без упоминаний, а модераторам и выше — уведомление в личку."""

from __future__ import annotations

from aiogram.methods import SendMessage, SendRichMessage

from bot.handlers import moderation
from bot.services.ranks import Rank

from . import test_e2e
from .test_e2e import ADMIN, GROUP, USER
from .test_moderation import _group_msg

world = test_e2e.world
MOD = 77


def _sent(session, chat: int) -> list:
    return [c for c in session.calls if isinstance(c, (SendMessage, SendRichMessage)) and c.chat_id == chat]


def _text(c) -> str:
    return c.text if isinstance(c, SendMessage) else c.rich_message.html


async def test_call_admins_notifies_in_dm_without_mentions(world):
    session, app, feed, message = world
    moderation._called._data.clear()
    await app.repo.set_rank(GROUP, MOD, Rank.MODERATOR, ADMIN, name="Петя")
    await app.repo.remember_username("petya_mod", MOD)
    for uid in (ADMIN, MOD):
        await app.repo.mark_started(uid)

    await feed(_group_msg(USER, "админы", 600))
    listing = _text(_sent(session, GROUP)[0])
    assert "tg://user?id=" not in listing  # никого не пингуем в чате
    assert "https://t.me/petya_mod" in listing and "Петя" in listing
    assert "Уведомление отправлено" in listing
    for uid in (ADMIN, MOD):
        dm = _sent(session, uid)[-1]
        assert "зовёт администраторов" in _text(dm)
        assert dm.reply_markup.inline_keyboard[0][0].url == "https://t.me/c/111/600"

    # Повтор в течение минуты — список есть, новых уведомлений нет.
    await feed(_group_msg(USER, "админы", 601))
    assert len(_sent(session, MOD)) == 1


async def test_ranks_word_only_lists(world):
    session, app, feed, message = world
    moderation._called._data.clear()
    await app.repo.mark_started(ADMIN)
    await feed(_group_msg(USER, "ранги", 610))
    assert not _sent(session, ADMIN)
    assert "Уведомление" not in _text(_sent(session, GROUP)[-1])


async def test_caller_is_not_notified(world):
    session, app, feed, message = world
    moderation._called._data.clear()
    await app.repo.mark_started(ADMIN)
    await feed(_group_msg(ADMIN, "админы", 620))
    assert not _sent(session, ADMIN)
