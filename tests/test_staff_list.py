"""«админы» / «ранги» — список состава без упоминаний и без уведомлений в личку."""

from __future__ import annotations

from aiogram.methods import SendMessage, SendRichMessage

from bot.services.ranks import Rank

from . import test_e2e
from .test_e2e import ADMIN, GROUP, USER
from .test_moderation import _group_msg

world = test_e2e.world
MOD = 77


async def test_admins_word_lists_quietly(world):
    session, app, feed, _message = world
    await app.repo.set_rank(GROUP, MOD, Rank.MODERATOR, ADMIN, name="Петя")
    await app.repo.remember_username("petya_mod", MOD)
    for uid in (ADMIN, MOD):
        await app.repo.mark_started(uid)
    await feed(_group_msg(USER, "админы", 600))
    sent = [c for c in session.calls if isinstance(c, (SendMessage, SendRichMessage))]
    assert {c.chat_id for c in sent} == {GROUP}  # в личку никому
    listing = sent[0].text if isinstance(sent[0], SendMessage) else sent[0].rich_message.html
    assert "tg://user?id=" not in listing and "https://t.me/petya_mod" in listing
