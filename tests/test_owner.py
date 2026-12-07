"""Владелец бота (OWNER_IDS): полный доступ без прав администратора в группе."""

from __future__ import annotations

from bot.config import _parse_ids
from bot.handlers.common import admin_groups
from bot.services.guard import Verdict

from .conftest import BOT_ID, GROUP, GROUP2, OWNER


async def test_owner_is_never_checked(env):
    # Владелец не подписан и даже не состоит в группе.
    for _ in range(40):
        assert await env.send(user_id=OWNER) is Verdict.EXEMPT
        env.clock.advance(0.1)
    assert env.gw.deleted == [] and env.gw.restricted == []
    assert env.gw.sent == []
    assert await env.app.repo.get_flood_state(GROUP, OWNER) == "normal"


async def test_owner_is_admin_everywhere(env):
    assert await env.app.perms.is_admin(GROUP, OWNER, fresh=True)
    assert await env.app.perms.is_admin(-100555, OWNER, fresh=True)
    env.gw.set_status(GROUP2, BOT_ID, "administrator")
    await env.app.repo.register_group(GROUP2, "Вторая")
    assert {g.chat_id for g in await admin_groups(env.app, OWNER)} == {GROUP, GROUP2}


async def test_regular_user_is_not_owner(env):
    assert not env.app.perms.is_owner(42)
    assert not await env.app.perms.is_admin(GROUP, 42)


def test_parse_owner_ids():
    assert _parse_ids("6714200331") == {6714200331}
    assert _parse_ids(" 1, 2 ;3 ") == {1, 2, 3}
    assert _parse_ids("") == frozenset()
