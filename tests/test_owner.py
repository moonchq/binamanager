"""Владелец бота (OWNER_IDS): в группах — обычный участник (самообслуживание — test_selfcare)."""

from __future__ import annotations

from bot.config import _parse_ids
from bot.handlers.common import admin_groups
from bot.services.guard import Verdict

from .conftest import GROUP, OWNER


async def test_owner_is_checked_like_everyone(env):
    # Владелец не подписан — защита проверяет его, как любого.
    assert await env.send(user_id=OWNER) is not Verdict.EXEMPT
    assert not await env.app.perms.is_admin(GROUP, OWNER, fresh=True)
    assert await admin_groups(env.app, OWNER) == []


async def test_regular_user_is_not_owner(env):
    assert not env.app.perms.is_owner(42)
    assert not await env.app.perms.is_admin(GROUP, 42)


def test_parse_owner_ids():
    assert _parse_ids("7000000001") == {7000000001}
    assert _parse_ids(" 1, 2 ;3 ") == {1, 2, 3}
    assert _parse_ids("") == frozenset()
