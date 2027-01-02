"""Только для выделенной пустой БД после alembic upgrade head."""

import asyncio
import os

import pytest
from sqlalchemy.exc import IntegrityError

from bot.database import create_engine, make_sessionmaker
from bot.repository import Repository
from tools.migrate_sqlite_to_postgres import migrate


@pytest.mark.skipif(not os.getenv("BINA_TEST_POSTGRES"), reason="нет отдельной PostgreSQL")
async def test_transfer(tmp_path, monkeypatch):
    url = os.environ["BINA_TEST_POSTGRES"]
    path = tmp_path / "source.db"
    src = await create_engine(f"sqlite+aiosqlite:///{path}")
    repo = Repository(make_sessionmaker(src))
    gid = -1001234567890
    await repo.register_group(gid, "Группа")
    await repo.luna_credit(42, 100, "purchase", external_id="test-charge")
    await repo.create_personal_bot(
        owner_id=42,
        bot_token_hash="fixture",
        bot_name="Sample",
        bot_username="sample",
        encrypted_token="opaque",
        telegram_bot_id=9000000000,
    )
    await src.dispose()
    old = path.read_bytes()
    assert await migrate(path, url) == await migrate(path, url, True)
    assert old == path.read_bytes()
    with pytest.raises(ValueError):
        await migrate(path, url, True)
    engine = await create_engine(url)
    try:
        repo = Repository(make_sessionmaker(engine))
        assert (await repo.get_group(gid)).title == "Группа"
        group = await repo.get_group(gid)
        assert await repo.replace_permissions(group, "{}")
        assert not await repo.replace_permissions(group, None)
        await repo.record_ad_deletion(gid)
        assert await repo.group_counts(gid, 0) == (0, 0, 0, 1)
        now = repo.now()
        monkeypatch.setattr(repo, "now", lambda: now)
        await repo.add_warn(gid, 42, 17, "first")
        await repo.add_warn(gid, 42, 17, "last")
        assert (await repo.warned_members(gid, now))[0][3] == ["last", "first"]
        assert await repo.remove_last_warn(gid, 42, now)
        assert [w.reason for w in await repo.active_warns(gid, 42, now)] == ["first"]
        assert (await repo.get_personal_bot_by_telegram_id(9000000000)).encrypted_token == "opaque"
        assert not await repo.luna_credit(42, 100, "purchase", external_id="test-charge")
        assert sum(await asyncio.gather(*(repo.luna_debit(42, 30, "test") for _ in range(10)))) == 3
        assert await repo.luna_balance(42) == 10
        assert all(await asyncio.gather(*(repo.luna_credit(42, 10, "test", external_id=f"pay{i}") for i in range(10))))
        assert sum(await asyncio.gather(*(repo.luna_credit(42, 1, "test", external_id="dup") for _ in range(8)))) == 1
        assert await repo.luna_balance(42) == 111
        async with engine.connect() as conn:
            assert (await conn.exec_driver_sql("SHOW timezone")).scalar() == "UTC"
        with pytest.raises(IntegrityError):
            async with engine.begin() as conn:
                await conn.exec_driver_sql("UPDATE wallets SET balance=-1 WHERE user_id=42")
        assert await repo.luna_balance(42) == 111
        tx = await repo.create_bot_transaction(42, -100, "bot_creation", external_id="order")
        await repo.create_personal_bot(42, "fixture2", "Test", "test", "opaque2", 9000000001, purchase_id=tx.id)
        assert await repo.luna_balance(42) == 11
        with pytest.raises(ValueError):
            await repo.create_personal_bot(42, "fixture3", "Test", "third", "opaque3", 9000000002, purchase_id=tx.id)
        assert not await repo.get_personal_bot_by_telegram_id(9000000002)
        from bot.models import StarOrder

        order = StarOrder(
            id="f" * 32,
            user_id=42,
            source_bot_id=9000000000,
            receiver_bot_id=9000000001,
            amount=100,
            stars=50,
            product="luna",
            status="open",
            created_at=now,
        )
        await repo.save_star_order(order)
        assert (
            sum(
                await asyncio.gather(*(repo.authorize_checkout(order.id, 9000000001, 42, 50, str(i)) for i in range(5)))
            )
            == 1
        )
        assert (
            sum(
                await asyncio.gather(
                    *(repo.luna_credit(42, 100, "purchase", external_id="x" * 200, order=order) for _ in range(5))
                )
            )
            == 1
        )
        assert await repo.luna_balance(42) == 111
        await repo.hold_refund(await repo.star_order(order.id))
        await repo.finish_refund(order.id, True)
        assert await repo.luna_balance(42) == 11
        from types import SimpleNamespace

        from bot import duel_store

        monkeypatch.setattr(duel_store, "_RANDOM", SimpleNamespace(randrange=lambda _: 0, sample=lambda *_: (0, 1)))
        await repo.luna_credit(43, 10, "test")
        duels = repo.duels
        challenge = await duels.create(gid, 999, (42, "Первый"), (43, "Второй"), 5)
        await duels.bind(challenge.id, 100)
        assert await duels.move(challenge.id, gid, 999, action="accept", user_id=43, revision=0, message_id=100) is None
        shots = await asyncio.gather(
            *(
                duels.move(challenge.id, gid, 999, action="shoot", user_id=42, revision=1, message_id=100)
                for _ in range(5)
            )
        )
        assert shots.count(None) == 1
        assert [await repo.luna_balance(uid) for uid in (42, 43)] == [6, 15]
        assert await duels.stats(43) == (1, 0)
        assert await duels.stats(43, gid) == (1, 0)
        from bot.models import OwnerBroadcast

        await repo.owner.track_chat(42, gid, "Чат PostgreSQL", True)
        assert (await repo.owner.chats(42, str(gid)))[0].title == "Чат PostgreSQL"
        await repo.mark_started(42, "Анастасия", "owner_pg")
        assert (await repo.owner.directory("@owner_pg"))[0].uid == 42
        assert await repo.owner.luna(42, 4, 60, "pg-adjustment")
        now += 60
        await repo.owner.reverse_luna()
        assert await repo.luna_balance(42) == 6
        await repo.owner.add_broadcast(
            OwnerBroadcast(
                id="pg-broadcast",
                owner_id=42,
                bot_id=42,
                audience="groups",
                source_ids=[12],
                buttons=[],
                due_at=now,
                repeat_seconds=0,
                delete_seconds=0,
                pin=False,
                status="scheduled",
                cycle=0,
            )
        )
        pending = await repo.owner.next_broadcast(42, 42)
        delivery = await repo.owner.claim_delivery(pending)
        assert delivery.chat_id == gid
        await repo.owner.delivery_result(delivery, "sent", [45], 0)
        assert await repo.owner.complete_broadcast(pending) == {"sent": 1}

        assert (await repo.get_personal_bot_by_telegram_id(9000000000)).subscription_until is None
        await repo.luna_credit(42, 300, "subscription-check")
        tx = await repo.create_bot_transaction(42, -99, "bot_creation", external_id="pg-plan")
        subscribed = await repo.create_personal_bot(
            42, "fixture4", "Test", "subscribed", "opaque4", 9000000003, purchase_id=tx.id, plan_code="m1"
        )
        assert subscribed.subscription_until == now + 30 * 86400
        renewals = await asyncio.gather(
            *(repo.renew_personal_bot(42, subscribed.id, "m1", "pg-renew") for _ in range(5))
        )
        assert sum(row is not None for row in renewals) == 1
        assert (await repo.get_personal_bot(subscribed.id)).subscription_until == now + 60 * 86400
        assert await repo.luna_balance(42) == 108
        now = subscribed.subscription_until + 27 * 86400
        assert await repo.due_subscription_reminders(now) == [(subscribed.id, now + 3 * 86400)]
        reminders = await asyncio.gather(
            *(repo.claim_subscription_reminder(subscribed.id, now + 3 * 86400, 3) for _ in range(3))
        )
        assert sum(row is not None for row in reminders) == 1
        assert await repo.due_subscription_reminders(now) == []
    finally:
        await engine.dispose()
