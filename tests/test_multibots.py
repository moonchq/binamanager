"""Мультиботы: оплата 310 Luna, повторные токены, возврат и изоляция групп."""

from __future__ import annotations

import asyncio

import pytest

from bot.handlers.common import owns_group
from bot.models import Group
from bot.services import botmanager
from bot.services.botmanager import BOT_PRICE, BotInfo, create_personal_bot, delete_personal_bot, set_bot_active
from bot.services.multibots import MultiBotManager
from bot.services.secretbox import TokenCipher, token_hash

from .conftest import GROUP, GROUP2, OWNER, USER

TOKEN = "123456789:AAH-very-secret-token-value_1234567890"
TOKEN2 = "987654321:BBH-another-secret-token_0987654321"


@pytest.fixture
def fake_validate(monkeypatch):
    async def fake(token: str):
        token = token.strip()
        if token == TOKEN:
            return BotInfo(101, "first_bot", "First"), ""
        if token == TOKEN2:
            return BotInfo(202, "second_bot", "Second"), ""
        return None, "Неверный токен."

    monkeypatch.setattr(botmanager, "validate_token", fake)
    return fake


@pytest.fixture
def secret_app(env):
    env.app.cipher = TokenCipher("test-master-key")
    env.app.multibots = None
    return env


async def _fund(env, user=OWNER, amount=500):
    assert await env.app.repo.luna_credit(user, amount, "test")


async def test_create_charges_once_and_stores_encrypted_token(env, fake_validate, secret_app):
    await _fund(env)
    result = await create_personal_bot(env.app, OWNER, TOKEN, "мой бот")
    assert result.ok and result.bot_id
    assert await env.app.repo.luna_balance(OWNER) == 500 - BOT_PRICE
    bots = await env.app.repo.list_personal_bots(OWNER)
    assert len(bots) == 1 and bots[0].bot_username == "first_bot"
    assert TOKEN not in bots[0].encrypted_token
    assert env.app.cipher.decrypt(bots[0].encrypted_token) == TOKEN
    # В БД лежит ключевой отпечаток, а не сам токен и не простой SHA-256.
    assert bots[0].bot_token_hash == env.app.cipher.fingerprint(TOKEN)
    assert bots[0].bot_token_hash != token_hash(TOKEN)
    assert env.app.cipher.verify_fingerprint(TOKEN, bots[0].bot_token_hash)
    tx = await env.app.repo.list_bot_transactions(OWNER)
    assert tx and tx[0].status == "completed" and tx[0].amount == -BOT_PRICE


async def test_same_token_is_not_charged_twice(env, fake_validate, secret_app):
    await _fund(env)
    first = await create_personal_bot(env.app, OWNER, TOKEN)
    second = await create_personal_bot(env.app, OWNER, TOKEN)
    assert first.ok
    assert not second.ok and second.duplicate
    assert await env.app.repo.luna_balance(OWNER) == 500 - BOT_PRICE
    assert len(await env.app.repo.list_personal_bots(OWNER)) == 1


async def test_not_enough_luna_creates_nothing(env, fake_validate, secret_app):
    result = await create_personal_bot(env.app, USER, TOKEN)
    assert not result.ok and result.insufficient
    assert await env.app.repo.luna_balance(USER) == 0
    assert await env.app.repo.list_personal_bots(USER) == []


async def test_refund_when_save_fails_after_charge(env, fake_validate, secret_app, monkeypatch):
    await _fund(env)

    async def boom(**kwargs):
        raise RuntimeError("disk full")

    monkeypatch.setattr(env.app.repo, "create_personal_bot", boom)
    result = await create_personal_bot(env.app, OWNER, TOKEN)
    assert not result.ok
    assert await env.app.repo.luna_balance(OWNER) == 500  # Luna вернулись
    assert await env.app.repo.list_personal_bots(OWNER) == []
    tx = await env.app.repo.list_bot_transactions(OWNER)
    assert tx and tx[0].status == "refunded"


async def test_retry_after_refund_creates_bot(env, fake_validate, secret_app, monkeypatch):
    await _fund(env)
    original = env.app.repo.create_personal_bot

    async def boom(**kwargs):
        raise RuntimeError("temporary")

    monkeypatch.setattr(env.app.repo, "create_personal_bot", boom)
    assert not (await create_personal_bot(env.app, OWNER, TOKEN)).ok
    assert await env.app.repo.luna_balance(OWNER) == 500

    monkeypatch.setattr(env.app.repo, "create_personal_bot", original)
    result = await create_personal_bot(env.app, OWNER, TOKEN)
    assert result.ok
    assert await env.app.repo.luna_balance(OWNER) == 500 - BOT_PRICE
    assert len(await env.app.repo.list_personal_bots(OWNER)) == 1


async def test_parallel_creation_charges_at_most_once(env, fake_validate, secret_app):
    await _fund(env)
    results = await asyncio.gather(
        create_personal_bot(env.app, OWNER, TOKEN),
        create_personal_bot(env.app, OWNER, TOKEN),
    )
    assert sum(1 for r in results if r.ok) == 1
    assert await env.app.repo.luna_balance(OWNER) == 500 - BOT_PRICE
    assert len(await env.app.repo.list_personal_bots(OWNER)) == 1


async def test_management_is_scoped_to_owner(env, fake_validate, secret_app):
    await _fund(env)
    r = await create_personal_bot(env.app, OWNER, TOKEN)
    bot_id = r.bot_id
    assert bot_id is not None
    assert not (await delete_personal_bot(env.app, USER, bot_id))[0]
    assert (await env.app.repo.get_personal_bot(bot_id)) is not None
    assert not (await set_bot_active(env.app, USER, bot_id, False))[0]

    ok, _ = await set_bot_active(env.app, OWNER, bot_id, False)
    assert ok and (await env.app.repo.get_personal_bot(bot_id)).is_active is False
    ok, _ = await set_bot_active(env.app, OWNER, bot_id, True)
    assert ok and (await env.app.repo.get_personal_bot(bot_id)).is_active is True

    ok, _ = await delete_personal_bot(env.app, OWNER, bot_id)
    assert ok and await env.app.repo.get_personal_bot(bot_id) is None


async def test_bot_cannot_manage_foreign_group(env):
    """Старые группы (owner_bot_id=None) обслуживает основной бот."""
    app = env.app
    app.main_bot_id = env.gw.bot_id
    old = Group(chat_id=GROUP, title="old", owner_bot_id=None)
    own = Group(chat_id=-1002, title="own", owner_bot_id=env.gw.bot_id)
    foreign = Group(chat_id=-1003, title="foreign", owner_bot_id=777)
    assert owns_group(app, old)
    assert owns_group(app, own)
    assert not owns_group(app, foreign)

    # Персональный бот: чужие и старые группы ему недоступны.
    app.gw.bot_id = 700
    assert not owns_group(app, old)
    assert not owns_group(app, own)
    assert owns_group(app, Group(chat_id=-1004, title="p", owner_bot_id=700))


async def test_stats_are_scoped_to_personal_bot(env):
    await env.app.repo.register_group(GROUP, "own", owner_bot_id=700)
    await env.app.repo.register_group(GROUP2, "foreign", owner_bot_id=777)
    await env.app.repo.note_member(GROUP, 1, "A")
    await env.app.repo.note_member(GROUP2, 2, "B")
    await env.app.repo.mark_started(1)
    await env.app.repo.mark_started(2)

    own = await env.app.repo.bot_stats(0, 0, bot_id=700)
    assert own["groups"] == 1
    assert own["users"] == 1
    assert own["active"] == 1

    all_groups = await env.app.repo.bot_stats(0, 0)
    assert all_groups["groups"] >= 2
    assert all_groups["users"] >= 2


async def test_manager_handles_bad_state_without_network(env, secret_app):
    manager = MultiBotManager(env.app.repo, env.app.cipher, lambda gw, uid: None, lambda: None)
    assert manager.running_ids() == []
    assert await manager.start_by_id(10_000) is False

    row = await env.app.repo.create_personal_bot(
        owner_id=OWNER, bot_token_hash="h", bot_name="x", bot_username="x_bot",
        encrypted_token="not-a-valid-secret", telegram_bot_id=1,
    )
    assert await manager.start_by_id(row.id) is False
    await manager.stop_by_id(row.id)  # не запущен — просто ничего не делает
    await manager.start_all()
    assert manager.running_ids() == []


async def test_manager_rejects_token_with_foreign_fingerprint(env, secret_app):
    """Зашифрованный токен есть, но отпечаток не совпадает — бот не запускается."""
    manager = MultiBotManager(env.app.repo, env.app.cipher, lambda gw, uid: None, lambda: None)
    row = await env.app.repo.create_personal_bot(
        owner_id=OWNER,
        bot_token_hash=env.app.cipher.fingerprint("999:another-token"),
        bot_name="x",
        bot_username="x_bot",
        encrypted_token=env.app.cipher.encrypt(TOKEN),
        telegram_bot_id=1,
    )
    # Проверка отпечатка отсекает подмену до обращения к Telegram.
    assert await manager.start_by_id(row.id) is False
    assert manager.running_ids() == []
