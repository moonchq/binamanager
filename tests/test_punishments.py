"""Универсальная система наказаний: настройки, лестница, защита, история."""

from __future__ import annotations

from bot.services.punishments import (
    ACTIONS,
    Level,
    Rules,
    describe_level,
    dump_levels,
    parse_levels,
    rules_from_setting,
)

from .conftest import ADMIN, CHANNEL, GROUP, USER


def _engine(env):
    engine = env.app.punishments
    engine._clock = env.clock
    return engine


def _group(env):
    return env.app.repo.get_group(GROUP)


async def test_default_behavior_deletes_only(env):
    app = env.app
    assert await app.repo.get_punishment_setting(GROUP, "mat") is None
    rules = rules_from_setting(None, "mat")
    assert rules.enabled and rules.level_for(1).action == "delete_only"

    result = await _engine(env).apply(await _group(env), USER, "Иван", 1, "mat", "бля")
    assert result.applied and result.deleted and not result.warned
    assert env.gw.deleted == [(GROUP, 1)]
    assert await app.repo.count_punishments(GROUP, "mat") == 1
    assert await app.repo.get_latest_violation(GROUP, USER, "mat") is not None


async def test_duplicate_message_is_not_punished_twice(env):
    engine = _engine(env)
    group = await _group(env)
    first = await engine.apply(group, USER, "Иван", 7, "mat", "бля")
    second = await engine.apply(group, USER, "Иван", 7, "mat", "бля")
    assert first.applied and not first.duplicate
    assert second.skipped and second.duplicate
    assert len(env.gw.deleted) == 1
    assert await env.app.repo.count_punishments(GROUP, "mat") == 1


async def test_trusted_and_admins_are_protected(env):
    app = env.app
    await app.repo.add_trusted(GROUP, USER, ADMIN)
    engine = _engine(env)
    group = await _group(env)
    r = await engine.apply(group, USER, "Иван", 11, "mat", "бля")
    assert r.skipped and r.protected
    assert env.gw.deleted == []

    r = await engine.apply(group, ADMIN, "Админ", 12, "mat", "бля")
    assert r.skipped and r.protected
    assert await app.repo.count_punishments(GROUP, "mat") == 0


async def test_ladder_warn_then_mute(env):
    app = env.app
    levels = [
        Level("delete_warn", warn_limit=1),
        Level("delete_mute", mute_duration=3600),
        Level("ban", ban_duration=86400),
    ]
    first = levels[0]
    await app.repo.upsert_punishment_setting(
        GROUP,
        "mat",
        action=first.action,
        mute_duration=first.mute_duration,
        ban_duration=first.ban_duration,
        warn_limit=first.warn_limit,
        reset_interval=0,
        enabled=True,
        levels=dump_levels(levels),
    )
    engine = _engine(env)
    group = await _group(env)

    r1 = await engine.apply(group, USER, "Иван", 21, "mat", "бля")
    assert r1.deleted and r1.warned and r1.violation_number == 1
    assert [r for r in env.gw.restricted] == []

    r2 = await engine.apply(group, USER, "Иван", 22, "mat", "бля")
    assert r2.violation_number == 2 and r2.muted
    assert env.gw.restricted and env.gw.restricted[0][:2] == (GROUP, USER)
    assert await app.repo.count_violations(GROUP, USER, "mat", int(env.clock())) == 2


async def test_counter_resets_after_interval(env):
    app = env.app
    await app.repo.upsert_punishment_setting(
        GROUP,
        "mat",
        action="delete_only",
        reset_interval=60,
        enabled=True,
    )
    engine = _engine(env)
    group = await _group(env)
    r1 = await engine.apply(group, USER, "Иван", 31, "mat", "бля")
    assert r1.violation_number == 1
    env.clock.advance(61)
    r2 = await engine.apply(group, USER, "Иван", 32, "mat", "бля")
    assert r2.violation_number == 1  # старый счётчик истёк


async def test_warn_limit_spans_several_violations(env):
    app = env.app
    levels = [Level("delete_warn", warn_limit=2), Level("delete_mute", mute_duration=600)]
    first = levels[0]
    await app.repo.upsert_punishment_setting(
        GROUP,
        "mat",
        action=first.action,
        mute_duration=first.mute_duration,
        ban_duration=first.ban_duration,
        warn_limit=first.warn_limit,
        reset_interval=0,
        enabled=True,
        levels=dump_levels(levels),
    )
    engine = _engine(env)
    group = await _group(env)
    r1 = await engine.apply(group, USER, "Иван", 61, "mat", "бля")
    r2 = await engine.apply(group, USER, "Иван", 62, "mat", "бля")
    r3 = await engine.apply(group, USER, "Иван", 63, "mat", "бля")
    assert r1.warned and r2.warned
    assert r3.muted and not r3.warned
    assert r3.violation_number == 3


async def test_missing_bot_rights_logs_explained_error(env):
    app = env.app
    await app.repo.update_group(GROUP, log_chat_id=CHANNEL)
    env.gw.set_status(GROUP, env.gw.bot_id, "member")  # бот больше не админ
    await app.repo.upsert_punishment_setting(
        GROUP,
        "mat",
        action="delete_mute",
        mute_duration=60,
        enabled=True,
    )
    result = await _engine(env).apply(await _group(env), USER, "Иван", 41, "mat", "бля")
    assert result.failed and not result.muted
    assert "Блокировка участников" in result.error
    log = env.gw.sent_to(CHANNEL)
    assert log and any("нельзя выдать мут" in item[1] for item in log)


async def test_disabled_setting_skips(env):
    await env.app.repo.upsert_punishment_setting(
        GROUP,
        "nsfw",
        action="delete_only",
        enabled=False,
    )
    result = await _engine(env).apply(await _group(env), USER, "Иван", 51, "nsfw", "18+")
    assert result.skipped and not result.applied
    assert env.gw.deleted == []


def test_levels_serialization_and_descriptions():
    levels = [Level("warn", warn_limit=2), Level("delete_mute", mute_duration=7200)]
    parsed = parse_levels(dump_levels(levels))
    assert parsed == tuple(levels)
    assert parse_levels("not json") == ()
    assert "2" in describe_level(levels[0]) and "предупреждение" in describe_level(levels[0]).lower()
    assert "2 часа" in describe_level(levels[1])
    assert describe_level(Level("ban", ban_duration=0)).endswith("навсегда")
    assert ACTIONS["delete_ban"]


def test_rules_from_legacy_single_action():
    class Setting:
        enabled = True
        levels = None
        action = "mute"
        mute_duration = 600
        ban_duration = 0
        warn_limit = 1
        reset_interval = 0

    rules = rules_from_setting(Setting(), "mat")
    assert isinstance(rules, Rules) and rules.legacy
    assert rules.level_for(99).action == "mute"
    assert rules.reset_interval == 0
