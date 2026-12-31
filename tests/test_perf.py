"""Оптимизации горячего пути: кэши вместо запросов к БД и Bot API."""

from __future__ import annotations

import datetime as dt

from aiogram.methods import GetChatAdministrators, GetChatMember
from aiogram.types import Chat, Message, User
from sqlalchemy import event

from bot.services.cache import TTLCache

from . import test_e2e
from .test_e2e import CHANNEL, GROUP

world = test_e2e.world


def test_cache_evicts_in_batches():
    now = [0.0]
    cache = TTLCache(max_size=100, clock=lambda: now[0])
    for i in range(1000):
        cache.set(i, True, 60)
    assert len(cache._data) <= 100 and cache.get(999) is True and cache.get(0) is None


async def test_repeat_messages_hit_no_db_and_one_admin_list(world):
    session, app, feed, _message = world
    users = list(range(2000, 2010))
    for u in users:
        session.statuses[(CHANNEL, u)] = "member"
    statements: list[str] = []
    engine = app.repo._sm.kw["bind"]
    event.listen(engine.sync_engine, "before_cursor_execute", lambda *a: statements.append(a[2]))

    async def say(uid: int, mid: int) -> None:
        await feed(
            {
                "message": Message(
                    message_id=mid,
                    date=dt.datetime.now(),
                    chat=Chat(id=GROUP, type="supergroup", title="Группа"),
                    from_user=User(id=uid, is_bot=False, first_name="u"),
                    text="обычное сообщение",
                )
            }
        )

    for i, u in enumerate(users):
        await say(u, 100 + i)
    first = len(statements)
    for i, u in enumerate(users):
        await say(u, 200 + i)
    assert len(statements) == first, statements[first:]  # второе сообщение — без SQL
    assert len(session.of(GetChatAdministrators)) == 1  # админы — один запрос на группу
    group_member_checks = [c for c in session.of(GetChatMember) if c.chat_id == GROUP]
    assert group_member_checks == []


def test_startup_objects_are_frozen():
    """После запуска долгоживущие объекты не обходятся сборщиком мусора."""
    import gc

    from bot.__main__ import _freeze_startup_objects

    try:
        if _freeze_startup_objects():
            assert gc.get_freeze_count() > 10_000
        else:  # 3.14.0–3.14.4: инкрементный сборщик, freeze там вредит
            assert gc.get_freeze_count() == 0
    finally:
        gc.unfreeze()
