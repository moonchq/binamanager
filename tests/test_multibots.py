"""Мультиботы: оплата подписок в Luna, повторные токены, возврат и изоляция групп."""

from __future__ import annotations

import asyncio

import pytest

from bot.handlers.common import owns_group
from bot.models import Group
from bot.repository import InsufficientFunds
from bot.services import botmanager
from bot.services.bot_plans import DAY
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


async def test_subscription_renews_once_and_can_become_lifetime(env, fake_validate, secret_app, monkeypatch):
    await _fund(env, amount=3000)
    repo = env.app.repo
    now = repo.now()
    monkeypatch.setattr(repo, "now", lambda: now)
    result = await create_personal_bot(env.app, OWNER, TOKEN, plan_code="m6")
    assert result.ok
    bot_id = result.bot_id
    assert (await repo.get_personal_bot(bot_id)).subscription_until == now + 180 * DAY
    assert await repo.renew_personal_bot(USER, bot_id, "y1", "wrong") is None
    results = await asyncio.gather(*(repo.renew_personal_bot(OWNER, bot_id, "y1", "same") for _ in range(3)))
    assert sum(row is not None for row in results) == 1
    assert (await repo.get_personal_bot(bot_id)).subscription_until == now + 545 * DAY
    assert await repo.luna_balance(OWNER) == 3000 - 449 - 799
    renewed = await repo.renew_personal_bot(OWNER, bot_id, "life", "forever")
    assert renewed.subscription_until is None
    assert await repo.renew_personal_bot(OWNER, bot_id, "m1", "after-lifetime") is None
    assert await repo.luna_balance(OWNER) == 253


async def test_expired_bot_renewal_starts_from_now_and_checks_balance(env, fake_validate, secret_app, monkeypatch):
    await _fund(env, amount=99)
    repo = env.app.repo
    initial = repo.now()
    result = await create_personal_bot(env.app, OWNER, TOKEN, plan_code="m1")
    bot_id = result.bot_id
    now = initial + 31 * DAY
    monkeypatch.setattr(repo, "now", lambda: now)
    assert not (await set_bot_active(env.app, OWNER, bot_id, True))[0]
    with pytest.raises(InsufficientFunds):
        await repo.renew_personal_bot(OWNER, bot_id, "m1", "expired")
    assert await repo.luna_balance(OWNER) == 0
    await _fund(env, amount=99)
    renewed = await repo.renew_personal_bot(OWNER, bot_id, "m1", "expired")
    assert renewed.subscription_until == now + 30 * DAY


async def test_subscription_reminders_retry_once_per_day_and_reset_after_renewal(
    env, fake_validate, secret_app, monkeypatch
):
    await _fund(env)
    repo = env.app.repo
    await repo.mark_started(OWNER)
    created = await create_personal_bot(env.app, OWNER, TOKEN)
    lifetime = await _make_manager_row(env, secret_app, TOKEN2, telegram_id=202)
    assert lifetime.subscription_until is None
    row = await repo.get_personal_bot(created.bot_id)
    now = row.subscription_until - 3 * DAY - 1
    monkeypatch.setattr(repo, "now", lambda: now)
    notifications = []
    failed = False

    async def notify(owner, message):
        nonlocal failed
        if not failed:
            failed = True
            raise OSError("Temporary failure")
        notifications.append((owner, message))

    first = MultiBotManager(repo, env.app.cipher, lambda _: None, lambda: None, notify=notify)
    second = MultiBotManager(repo, env.app.cipher, lambda _: None, lambda: None, notify=notify)
    await first.remind_subscriptions()
    assert not notifications
    now += 1
    with pytest.raises(OSError):
        await first.remind_subscriptions()

    for days in (3, 2, 1):
        await asyncio.gather(first.remind_subscriptions(), second.remind_subscriptions())
        assert len(notifications) == 4 - days
        owner_id, text = notifications[-1]
        assert owner_id == OWNER and "@first_bot" in text
        assert {3: "3 дня", 2: "2 дня", 1: "1 день"}[days] in text
        now += DAY
    await second.remind_subscriptions()
    assert len(notifications) == 3

    renewed = await repo.renew_personal_bot(OWNER, row.id, "m1", "reminder-reset")
    now = renewed.subscription_until - 3 * DAY
    await second.remind_subscriptions()
    assert len(notifications) == 4 and "3 дня" in notifications[-1][1]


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
    manager = MultiBotManager(env.app.repo, env.app.cipher, lambda gw: None, lambda: None)
    assert manager.running_ids() == []
    assert await manager.start_by_id(10_000) is False

    row = await env.app.repo.create_personal_bot(
        owner_id=OWNER,
        bot_token_hash="h",
        bot_name="x",
        bot_username="x_bot",
        encrypted_token="not-a-valid-secret",
        telegram_bot_id=1,
    )
    assert await manager.start_by_id(row.id) is False
    await manager.stop_by_id(row.id)  # не запущен — просто ничего не делает
    await manager.start_all()
    assert manager.running_ids() == []


async def test_manager_rejects_token_with_foreign_fingerprint(env, secret_app):
    """Зашифрованный токен есть, но отпечаток не совпадает — бот не запускается."""
    manager = MultiBotManager(env.app.repo, env.app.cipher, lambda gw: None, lambda: None)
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


# ---------- безопасность токенов, замена, удаление и миграция ----------
async def test_rejects_main_bot_token_and_never_charges(env, secret_app, monkeypatch):
    token = "999999999:MAIN-secret-token-value_1234567890"
    info = BotInfo(env.gw.bot_id, "testbot", "Test")
    original = botmanager.validate_token

    async def fake(value: str):
        if value == token:
            return info, ""
        return await original(value)

    monkeypatch.setattr(botmanager, "validate_token", fake)
    await _fund(env)
    result = await create_personal_bot(env.app, OWNER, token)
    assert not result.ok and "основного бота" in result.error
    assert await env.app.repo.luna_balance(OWNER) == 500
    assert await env.app.repo.list_personal_bots(OWNER) == []


async def test_change_token_validates_duplicates_main_and_rolls_back(env, fake_validate, secret_app, monkeypatch):
    await _fund(env, OWNER, 1000)
    first = await create_personal_bot(env.app, OWNER, TOKEN)
    second = await create_personal_bot(env.app, OWNER, TOKEN2)
    assert first.ok and second.ok and first.bot_id and second.bot_id
    bot_id = first.bot_id

    # Тот же токен и токен другого бота не принимаются.
    ok, msg = await botmanager.change_personal_bot_token(env.app, OWNER, bot_id, TOKEN)
    assert not ok and "уже установлен" in msg
    ok, msg = await botmanager.change_personal_bot_token(env.app, OWNER, bot_id, TOKEN2)
    assert not ok and "уже добавлен" in msg

    # Токен основного бота запрещён.
    main_token = "999999999:MAIN-secret-token-value_1234567890"
    original_validate = botmanager.validate_token

    async def extended(value: str):
        if value == main_token:
            return BotInfo(env.gw.bot_id, "testbot", "Test"), ""
        return await original_validate(value)

    monkeypatch.setattr(botmanager, "validate_token", extended)
    ok, msg = await botmanager.change_personal_bot_token(env.app, OWNER, bot_id, main_token)
    assert not ok and "основного бота" in msg

    # Владелец чужого бота не может менять токен.
    assert not (await botmanager.change_personal_bot_token(env.app, USER, bot_id, TOKEN))[0]

    # Новый токен должен принадлежать боту с той же подпиской.
    new_token = "555555555:NEW-secret-token-value_1234567890"

    async def with_new(value: str):
        if value == new_token:
            return BotInfo(303, "third_bot", "Third"), ""
        return await original_validate(value)

    monkeypatch.setattr(botmanager, "validate_token", with_new)
    ok, msg = await botmanager.change_personal_bot_token(env.app, OWNER, bot_id, new_token)
    assert not ok and "отдельную подписку" in msg

    async def rotated(value: str):
        if value == new_token:
            return BotInfo(101, "first_bot_new", "First renamed"), ""
        return await original_validate(value)

    monkeypatch.setattr(botmanager, "validate_token", rotated)
    ok, msg = await botmanager.change_personal_bot_token(env.app, OWNER, bot_id, new_token)
    assert ok and "заменён" in msg
    row = await env.app.repo.get_personal_bot(bot_id)
    assert row.bot_username == "first_bot_new" and row.telegram_bot_id == 101
    assert env.app.cipher.decrypt(row.encrypted_token) == new_token
    assert row.bot_token_hash == env.app.cipher.fingerprint(new_token)
    assert new_token not in msg


async def test_failed_token_change_restores_old_secret(env, fake_validate, secret_app, monkeypatch):
    await _fund(env)
    created = await create_personal_bot(env.app, OWNER, TOKEN)
    assert created.ok and created.bot_id
    before = await env.app.repo.get_personal_bot(created.bot_id)
    new_token = "555555555:FAIL-secret-token-value_1234567890"
    original_validate = botmanager.validate_token

    async def with_new(value: str):
        if value == new_token:
            return BotInfo(101, "first_bot_new", "First renamed"), ""
        return await original_validate(value)

    monkeypatch.setattr(botmanager, "validate_token", with_new)

    class FailingManager:
        def __init__(self):
            self.stopped = []

        async def stop_by_id(self, bot_id: int):
            self.stopped.append(bot_id)

        async def start_by_id(self, bot_id: int):
            return False

    manager = FailingManager()
    env.app.multibots = manager
    ok, msg = await botmanager.change_personal_bot_token(env.app, OWNER, created.bot_id, new_token)
    assert not ok and "прежний токен" in msg
    assert manager.stopped
    after = await env.app.repo.get_personal_bot(created.bot_id)
    assert after.encrypted_token == before.encrypted_token
    assert after.bot_token_hash == before.bot_token_hash
    assert env.app.cipher.decrypt(after.encrypted_token) == TOKEN
    assert after.bot_username == "first_bot" and after.telegram_bot_id == 101


async def test_delete_frees_owned_groups_and_keeps_foreign(env, fake_validate, secret_app):
    await _fund(env)
    created = await create_personal_bot(env.app, OWNER, TOKEN)
    bot_id = created.bot_id
    own_group, foreign_group = -1007001, -1007002
    await env.app.repo.register_group(own_group, "Own", owner_bot_id=101)
    await env.app.repo.register_group(foreign_group, "Foreign", owner_bot_id=777)
    other = await _make_manager_row(env, secret_app, TOKEN2, telegram_id=777)
    await env.app.repo.add_bot_group(bot_id, own_group, own_group, "Own")
    await env.app.repo.add_bot_group(bot_id, foreign_group, foreign_group, "Foreign")
    await env.app.repo.add_bot_group(other.id, own_group, own_group, "Own")
    await env.app.repo.upsert_punishment_setting(own_group, "ad", "delete_only")
    await env.app.repo.upsert_punishment_setting(foreign_group, "ad", "warn")
    await env.app.repo.add_bot_error(bot_id, "test error")

    ok, _ = await delete_personal_bot(env.app, OWNER, bot_id)
    assert ok
    assert await env.app.repo.get_personal_bot(bot_id) is None
    assert await env.app.repo.get_group(own_group) is None  # освобождена от удалённого бота
    assert await env.app.repo.get_group(foreign_group) is not None
    assert await env.app.repo.list_bot_groups(bot_id) == []
    assert await env.app.repo.count_bot_errors(bot_id) == 0
    assert await env.app.repo.get_punishment_setting(own_group, "ad") is None
    assert (await env.app.repo.get_punishment_setting(foreign_group, "ad")).action == "warn"
    assert (await env.app.repo.list_bot_groups(other.id))[0].group_id == own_group


# ---------- рантайм: запуск, остановка, восстановление, повторы ----------
async def _make_manager_row(env, secret_app, token=TOKEN, telegram_id=101):
    return await env.app.repo.create_personal_bot(
        owner_id=OWNER,
        bot_token_hash=env.app.cipher.fingerprint(token),
        bot_name="First",
        bot_username="first_bot",
        encrypted_token=env.app.cipher.encrypt(token),
        telegram_bot_id=telegram_id,
    )


async def test_manager_start_stop_double_start_and_restore(env, secret_app, fake_validate, monkeypatch):
    from types import SimpleNamespace

    import bot.services.multibots as mb

    await _fund(env)
    result = await create_personal_bot(env.app, OWNER, TOKEN)
    row = await env.app.repo.get_personal_bot(result.bot_id)
    events: list[str] = []
    instances: list = []

    class FakeSession:
        def __init__(self):
            self.closed = False

        def middleware(self, mw):
            self._mw = mw

        async def close(self):
            self.closed = True

    class FakeBot:
        def __init__(self, token, default=None, session=None):
            self.token = token
            self.session = FakeSession()
            instances.append(self)

        async def get_me(self):
            events.append("get_me")
            return SimpleNamespace(id=101, username="first_bot")

        async def delete_webhook(self, **kwargs):
            events.append("delete_webhook")
            return True

        async def get_updates(self, **kwargs):
            events.append("get_updates")
            await asyncio.Event().wait()

    class FakeTidy:
        def __init__(self):
            self.closed = False

        async def close(self):
            self.closed = True

    class FakeDP:
        def resolve_used_update_types(self):
            return ["message"]

        async def feed_update(self, bot, update, app=None):
            return None

    def make_context(gw):
        return SimpleNamespace(gw=gw, tidy=FakeTidy())

    monkeypatch.setattr(mb, "Bot", FakeBot)
    manager = MultiBotManager(
        env.app.repo,
        env.app.cipher,
        make_context,
        FakeDP,
        main_bot_id=env.gw.bot_id,
        notify=None,
    )
    assert await manager.start_by_id(row.id)
    for _ in range(100):
        if "get_updates" in events:
            break
        await asyncio.sleep(0.005)
    assert events[:3] == ["get_me", "delete_webhook", "get_updates"]
    assert len(instances) == 1 and manager.running_ids() == [row.id]

    # Повторный запуск не создаёт вторую копию бота и вторую сессию.
    assert await manager.start_by_id(row.id) is True
    assert len(instances) == 1
    stored = await env.app.repo.get_personal_bot(row.id)
    assert stored.runtime_status == "running" and stored.last_started_at > 0

    await manager.stop_by_id(row.id)
    entry = instances[0]
    assert entry.session.closed
    assert manager.running_ids() == []
    stored = await env.app.repo.get_personal_bot(row.id)
    assert stored.runtime_status == "stopped" and stored.last_stopped_at > 0

    # Имитация рестарта процесса: start_all поднимает сохранённого активного бота.
    events.clear()
    instances.clear()
    restored = MultiBotManager(
        env.app.repo,
        env.app.cipher,
        make_context,
        FakeDP,
        main_bot_id=env.gw.bot_id,
        notify=None,
    )
    await restored.start_all()
    assert restored.running_ids() == [row.id] and len(instances) == 1
    await env.app.repo.register_group(GROUP, "Own", owner_bot_id=101)
    await env.app.repo.update_group(GROUP, rules_text="Правила тестовой группы")
    await env.app.repo.add_bot_group(row.id, GROUP, GROUP, "Own")
    monkeypatch.setattr(env.app.repo, "now", lambda: row.subscription_until)
    await restored.expire_subscriptions()
    assert (await env.app.repo.get_group(GROUP)).rules_text == "Правила тестовой группы"
    assert (await env.app.repo.list_bot_groups(row.id))[0].group_id == GROUP
    assert restored.running_ids() == [] and instances[0].session.closed
    assert (await env.app.repo.get_personal_bot(row.id)).is_active
    assert not await restored.start_by_id(row.id)

    await env.app.repo.renew_personal_bot(OWNER, row.id, "m1", "restart")
    await restored.refresh_subscription(row.id)
    assert restored.running_ids() == [row.id]
    await restored.stop_all()


async def test_manager_retries_transient_conflict_and_records_restart(env, secret_app, monkeypatch):

    from aiogram.exceptions import TelegramConflictError

    import bot.services.multibots as mb

    row = await _make_manager_row(env, secret_app)

    class FakeBot:
        def __init__(self):
            self.webhooks = 0

        async def delete_webhook(self, **kwargs):
            self.webhooks += 1
            return True

    class FakeManager(MultiBotManager):
        pass

    manager = FakeManager(env.app.repo, env.app.cipher, lambda gw: None, lambda: None, main_bot_id=env.gw.bot_id)
    calls: list[int] = []

    async def poll(bot, dp, app, allowed, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise TelegramConflictError(method=None, message="can't use getUpdates while webhook is active")

    async def no_sleep(delay):
        return None

    monkeypatch.setattr(manager, "_poll_loop", poll)
    monkeypatch.setattr(mb.asyncio, "sleep", no_sleep)
    bot = FakeBot()
    await manager._supervise(bot, None, None, [], row.id, OWNER, "first_bot", 101)
    assert len(calls) == 2 and bot.webhooks == 1  # webhook сброшен перед повтором
    stored = await env.app.repo.get_personal_bot(row.id)
    assert stored.restart_count == 1
    assert stored.runtime_status == "stopped"
    errors = await env.app.repo.list_bot_errors(row.id)
    assert len(errors) == 1 and "Конфликт" in errors[0].error


async def test_manager_error_text_and_logs_never_contain_token(env, secret_app, caplog):
    import logging

    row = await _make_manager_row(env, secret_app)
    manager = MultiBotManager(env.app.repo, env.app.cipher, lambda gw: None, lambda: None, main_bot_id=env.gw.bot_id)

    async def poll(bot, dp, app, allowed, **kwargs):
        raise RuntimeError(f"upstream failed for {TOKEN}")

    manager._poll_loop = poll
    with caplog.at_level(logging.ERROR):
        await manager._supervise(object(), None, None, [], row.id, OWNER, "first_bot", 101)
    stored = await env.app.repo.get_personal_bot(row.id)
    errors = await env.app.repo.list_bot_errors(row.id)
    assert stored.runtime_status == "error"
    assert errors and "***" in errors[0].error
    assert TOKEN not in (stored.last_error or "")
    assert all(TOKEN not in e.error for e in errors)
    assert TOKEN not in caplog.text


async def test_poll_loop_retries_short_bad_gateway_without_alert(env, secret_app, monkeypatch):
    from aiogram.exceptions import TelegramServerError

    import bot.services.multibots as mb

    row = await _make_manager_row(env, secret_app)
    monkeypatch.setattr(mb, "INITIAL_RESTART_BACKOFF", 0.01)
    monkeypatch.setattr(mb, "MAX_RESTART_BACKOFF", 0.02)
    notified: list[tuple[int, str]] = []

    async def notify(owner_id: int, text: str) -> None:
        notified.append((owner_id, text))

    class FakeBot:
        def __init__(self) -> None:
            self.calls = 0

        async def get_updates(self, **kwargs):
            self.calls += 1
            if self.calls <= 2:
                raise TelegramServerError(method=None, message="Bad Gateway")
            if self.calls == 3:
                return []
            await asyncio.Event().wait()

    manager = MultiBotManager(env.app.repo, env.app.cipher, lambda gw: None, lambda: None, notify=notify)
    bot = FakeBot()
    task = asyncio.create_task(
        manager._poll_loop(bot, None, None, ["message"], bot_id=row.id, owner_id=OWNER, username="first_bot")
    )
    for _ in range(200):
        if bot.calls >= 4:
            break
        await asyncio.sleep(0.005)
    assert bot.calls >= 4  # цикл не вышел и не перезапускал бота
    assert notified == []
    assert await env.app.repo.list_bot_errors(row.id) == []
    stored = await env.app.repo.get_personal_bot(row.id)
    assert stored.last_error is None
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_poll_loop_alerts_once_on_long_outage_and_clears_after_recovery(env, secret_app, monkeypatch):
    from aiogram.exceptions import TelegramServerError

    import bot.services.multibots as mb

    row = await _make_manager_row(env, secret_app)
    await env.app.repo.mark_started(OWNER)
    monkeypatch.setattr(mb, "INITIAL_RESTART_BACKOFF", 0.01)
    monkeypatch.setattr(mb, "MAX_RESTART_BACKOFF", 0.02)
    monkeypatch.setattr(mb, "TRANSIENT_ALERT_AFTER", 0.0)
    notified: list[tuple[int, str]] = []

    async def notify(owner_id: int, text: str) -> None:
        notified.append((owner_id, text))

    class FakeBot:
        def __init__(self) -> None:
            self.calls = 0

        async def get_updates(self, **kwargs):
            self.calls += 1
            if self.calls <= 2:
                raise TelegramServerError(method=None, message="Bad Gateway")
            if self.calls == 3:
                return []
            await asyncio.Event().wait()

    manager = MultiBotManager(env.app.repo, env.app.cipher, lambda gw: None, lambda: None, notify=notify)
    bot = FakeBot()
    task = asyncio.create_task(
        manager._poll_loop(bot, None, None, ["message"], bot_id=row.id, owner_id=OWNER, username="first_bot")
    )
    for _ in range(200):
        stored = await env.app.repo.get_personal_bot(row.id)
        if bot.calls >= 4 and stored.runtime_status == "running":
            break
        await asyncio.sleep(0.005)
    assert bot.calls >= 4
    assert len(notified) == 1
    assert "временно недоступен" in notified[0][1]
    errors = await env.app.repo.list_bot_errors(row.id)
    assert len(errors) == 1 and "Bad Gateway" in errors[0].error
    assert stored.runtime_status == "running" and stored.last_error is None
    assert stored.restart_count == 0
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_poll_loop_processes_more_than_concurrency_limit(env, secret_app, monkeypatch):
    from types import SimpleNamespace

    import bot.services.multibots as mb

    monkeypatch.setattr(mb, "MAX_CONCURRENT_UPDATES", 8)
    manager = MultiBotManager(env.app.repo, env.app.cipher, lambda gw: None, lambda: None)
    count = 0
    done = asyncio.Event()

    class FakeBot:
        def __init__(self):
            self.calls = 0

        async def get_updates(self, **kwargs):
            self.calls += 1
            if self.calls == 1:
                return [SimpleNamespace(update_id=i) for i in range(1, 25)]
            await asyncio.Event().wait()

    class FakeDP:
        async def feed_update(self, bot, update, app=None):
            nonlocal count
            await asyncio.sleep(0)
            count += 1
            if count >= 24:
                done.set()

    task = asyncio.create_task(manager._poll_loop(FakeBot(), FakeDP(), None, ["message"]))
    await asyncio.wait_for(done.wait(), timeout=3)
    assert count == 24
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_migration_adds_runtime_columns_and_errors_table(tmp_path):
    import sqlite3

    from bot.database import create_engine, make_sessionmaker
    from bot.repository import Repository

    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.execute(
        "CREATE TABLE personal_bots (id INTEGER PRIMARY KEY AUTOINCREMENT, owner_id BIGINT, "
        "bot_token_hash VARCHAR(128), bot_name VARCHAR(128), bot_username VARCHAR(64), "
        "encrypted_token TEXT, telegram_bot_id BIGINT, is_active BOOLEAN, description VARCHAR(512), "
        "created_at BIGINT, updated_at BIGINT)"
    )
    con.execute(
        "INSERT INTO personal_bots (id, owner_id, bot_token_hash, bot_name, bot_username, "
        "encrypted_token, telegram_bot_id, is_active, created_at, updated_at) "
        "VALUES (1, 7000000001, 'hash', 'Old', 'old_bot', 'enc', 101, 1, 1, 1)"
    )
    con.commit()
    con.close()

    engine = await create_engine(f"sqlite+aiosqlite:///{path}")
    try:
        repo = Repository(make_sessionmaker(engine))
        row = await repo.get_personal_bot(1)
        assert row is not None and row.bot_username == "old_bot" and row.is_active
        assert row.runtime_status == "stopped"
        assert row.last_error is None and row.restart_count == 0
        assert row.last_started_at == 0 and row.last_stopped_at == 0
        await repo.add_bot_error(1, "test")
        assert (await repo.list_bot_errors(1))[0].error == "test"
        await repo.set_bot_runtime(1, "running", started=True)
        fresh = await repo.get_personal_bot(1)
        assert fresh.runtime_status == "running" and fresh.last_started_at > 0
    finally:
        await engine.dispose()


async def test_poll_network_reconnect_preserves_offset_and_outgoing_session(monkeypatch):
    from aiogram import Bot
    from aiogram.client.telegram import TelegramAPIServer
    from aiohttp import web
    from aiohttp.test_utils import TestServer

    import bot.services.multibots as mb

    class FakeDispatcher:
        async def feed_update(self, bot, update, app):
            assert update.update_id == 42

    offsets = []
    connectors = []
    recovered = asyncio.Event()

    async def updates(request):
        offsets.append((await request.post()).get("offset"))
        connectors.append((await session.polling.create_session()).connector)
        if len(offsets) == 1:
            return web.json_response({"ok": True, "result": [{"update_id": 42}]})
        if len(offsets) <= 3:
            request.transport.close()
        else:
            recovered.set()
        return web.json_response({"ok": True, "result": []})

    server_app = web.Application()
    server_app.router.add_post("/{token}/getUpdates", updates)
    monkeypatch.setattr(mb, "INITIAL_RESTART_BACKOFF", 0.01)
    async with TestServer(server_app) as server:
        session = mb.PersonalBotSession(api=TelegramAPIServer.from_base(str(server.make_url("/")).rstrip("/")))
        async with Bot(TOKEN, session=session) as bot:
            outgoing = await session.create_session()
            manager = MultiBotManager(None, None, None, None)
            task = asyncio.create_task(manager._poll_loop(bot, FakeDispatcher(), None, ["message"]))
            try:
                await asyncio.wait_for(recovered.wait(), 3)
                assert offsets[:4] == [None, "43", "43", "43"]
                assert connectors[0] is connectors[1]
                assert connectors[1].closed and connectors[2].closed
                assert connectors[3] is not connectors[2]
                assert not outgoing.closed
            finally:
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
        assert connectors[-1].closed and outgoing.closed


def test_network_error_diagnostics_and_extended_outage():
    import socket

    from aiogram.exceptions import TelegramNetworkError, TelegramRetryAfter

    import bot.services.multibots as mb

    error = TelegramNetworkError(method=None, message=TOKEN)
    error.original = socket.gaierror(TOKEN)
    assert "DNS" in mb.safe_error(error)
    assert TOKEN not in mb.safe_error(error)
    error.original = TimeoutError(TOKEN)
    assert "вовремя" in mb.safe_error(error)
    assert mb._retry_delay(10000, error) == mb.MAX_RESTART_BACKOFF
    assert mb._retry_delay(1, TelegramRetryAfter(method=None, message="wait", retry_after=120)) >= 120
