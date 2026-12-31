"""Пункты 6–8 ТЗ: CAPTCHA, снятие ограничения, мут; защита CAPTCHA."""

from __future__ import annotations

from bot.services.captcha import MAX_PER_HOUR, Answer, Issue
from bot.services.guard import Verdict

from .conftest import ADMIN, CHANNEL, GROUP, USER


async def _flood(env, n: int, step: float = 0.5, user_id: int = USER):
    verdicts = []
    for _ in range(n):
        verdicts.append(await env.send(user_id=user_id))
        env.clock.advance(step)
    return verdicts


async def _captcha_for(env, user_id: int = USER):
    return await env.app.repo.pending_captcha(GROUP, user_id)


async def test_normal_active_chat_is_not_spam(env):
    env.gw.set_status(CHANNEL, USER, "member")
    # Живая переписка: 30 сообщений, по одному в 2 секунды.
    verdicts = await _flood(env, 30, step=2)
    assert set(verdicts) == {Verdict.OK}


async def test_album_counts_as_one_message(env):
    env.gw.set_status(CHANNEL, USER, "member")
    for _ in range(10):
        assert await env.send(media_group_id="album1") is Verdict.OK
    assert await env.app.repo.get_flood_state(GROUP, USER) == "normal"


async def test_6_captcha_sent_only_to_violator(env):
    env.gw.set_status(CHANNEL, USER, "member")
    env.gw.set_status(CHANNEL, 43, "member")
    await env.app.repo.mark_started(USER)
    await env.app.repo.mark_started(43)

    await env.send(user_id=43)  # другой участник пишет нормально
    verdicts = await _flood(env, 8, step=0.3)
    assert verdicts[-1] is Verdict.CAPTCHA

    dm = env.gw.sent_to(USER)
    assert len(dm) == 1 and "Проверка" in dm[0][1]
    assert env.gw.sent_to(43) == []
    # CAPTCHA не показывается в группе.
    assert all("= ?" not in t for _, t, _ in env.gw.sent_to(GROUP))


async def test_captcha_link_in_group_if_user_never_started(env):
    env.gw.set_status(CHANNEL, USER, "member")
    verdicts = await _flood(env, 8, step=0.3)
    assert verdicts[-1] is Verdict.CAPTCHA
    assert env.gw.sent_to(USER) == []  # в личку не пишем
    group_msgs = env.gw.sent_to(GROUP)
    assert len(group_msgs) == 1
    _, text, kb = group_msgs[0]
    assert "= ?" not in text
    assert kb.inline_keyboard[0][0].url == f"https://t.me/testbot?start=cap_{GROUP}"


async def test_suspicious_messages_are_deleted_until_captcha(env):
    env.gw.set_status(CHANNEL, USER, "member")
    await env.app.repo.mark_started(USER)
    await _flood(env, 8, step=0.3)
    env.clock.advance(30)  # окно прошло, но ограничение действует
    assert await env.send() is Verdict.RESTRICTED


async def test_7_solved_captcha_lifts_restriction(env):
    env.gw.set_status(CHANNEL, USER, "member")
    await env.app.repo.mark_started(USER)
    await _flood(env, 8, step=0.3)
    captcha = await _captcha_for(env)

    result, _ = await env.app.captcha.answer(captcha.id, USER, captcha.answer_idx)
    assert result is Answer.SOLVED
    await env.app.guard.captcha_solved(GROUP, USER)
    assert await env.app.repo.get_flood_state(GROUP, USER) == "normal"
    assert await env.send() is Verdict.OK


async def test_8_continued_spam_leads_to_mute(env):
    env.gw.set_status(CHANNEL, USER, "member")
    await env.app.repo.mark_started(USER)
    verdicts = await _flood(env, 14, step=0.3)
    assert Verdict.CAPTCHA in verdicts
    assert verdicts[-1] is Verdict.MUTED
    group_id, user_id, until = env.gw.restricted[0]
    assert (group_id, user_id) == (GROUP, USER)
    assert 30 * 60 - 1 <= until - int(env.clock()) <= 30 * 60
    assert await env.app.repo.count_punishments(GROUP, "mute") == 1
    assert await env.app.repo.count_punishments(GROUP, "captcha") == 1


async def test_configured_flood_punishment_overrides_default_mute(env):
    env.gw.set_status(CHANNEL, USER, "member")
    await env.app.repo.mark_started(USER)
    env.app.punishments._clock = env.clock
    await env.app.repo.upsert_punishment_setting(
        GROUP,
        "flood",
        action="delete_mute",
        mute_duration=120,
        enabled=True,
    )
    verdicts = await _flood(env, 14, step=0.3)
    assert verdicts[-1] is Verdict.MUTED
    group_id, user_id, until = env.gw.restricted[-1]
    assert (group_id, user_id) == (GROUP, USER)
    assert 118 <= until - int(env.clock()) <= 120
    assert await env.app.repo.count_punishments(GROUP, "flood") == 1


async def test_mute_settings_are_applied(env):
    env.gw.set_status(CHANNEL, USER, "member")
    await env.app.repo.update_group(GROUP, captcha_threshold=3, mute_threshold=5, mute_minutes=7)
    verdicts = await _flood(env, 5, step=0.3)
    assert verdicts[2] is Verdict.CAPTCHA
    assert verdicts[-1] is Verdict.MUTED
    assert env.gw.restricted[0][2] - int(env.clock()) <= 7 * 60


async def test_admins_not_subject_to_antiflood(env):
    env.gw.set_status(CHANNEL, ADMIN, "member")
    verdicts = await _flood(env, 30, step=0.1, user_id=ADMIN)
    assert set(verdicts) == {Verdict.OK}
    assert env.gw.restricted == []


async def test_flood_disabled(env):
    env.gw.set_status(CHANNEL, USER, "member")
    await env.app.repo.update_group(GROUP, flood_enabled=False)
    assert set(await _flood(env, 20, step=0.1)) == {Verdict.OK}


# ---------- защита CAPTCHA ----------
async def _issued(env):
    await env.app.repo.mark_started(USER)
    await env.app.repo.set_flood_state(GROUP, USER, "suspicious")
    assert await env.app.captcha.issue(GROUP, USER, "g") is Issue.SENT
    return await _captcha_for(env)


async def test_captcha_cannot_be_reused(env):
    c = await _issued(env)
    assert (await env.app.captcha.answer(c.id, USER, c.answer_idx))[0] is Answer.SOLVED
    assert (await env.app.captcha.answer(c.id, USER, c.answer_idx))[0] is Answer.USED


async def test_captcha_only_for_its_owner(env):
    c = await _issued(env)
    assert (await env.app.captcha.answer(c.id, 7777, c.answer_idx))[0] is Answer.FOREIGN
    # Владелец всё ещё может ответить.
    assert (await env.app.captcha.answer(c.id, USER, c.answer_idx))[0] is Answer.SOLVED


async def test_wrong_answer_burns_captcha(env):
    c = await _issued(env)
    wrong = (c.answer_idx + 1) % 6
    assert (await env.app.captcha.answer(c.id, USER, wrong))[0] is Answer.WRONG
    # Подобрать правильный вариант на той же CAPTCHA нельзя.
    assert (await env.app.captcha.answer(c.id, USER, c.answer_idx))[0] is Answer.USED


async def test_expired_captcha_rejected(env):
    c = await _issued(env)
    env.clock.advance(601)
    assert (await env.app.captcha.answer(c.id, USER, c.answer_idx))[0] is Answer.EXPIRED


async def test_new_captcha_invalidates_old_one(env):
    c1 = await _issued(env)
    assert await env.app.captcha.issue(GROUP, USER, "g", force=True) is Issue.SENT
    assert (await env.app.captcha.answer(c1.id, USER, c1.answer_idx))[0] is Answer.USED


async def test_captcha_hourly_limit(env):
    await _issued(env)
    for _ in range(MAX_PER_HOUR - 1):
        assert await env.app.captcha.issue(GROUP, USER, "g", force=True) is Issue.SENT
    assert await env.app.captcha.issue(GROUP, USER, "g", force=True) is Issue.LIMIT
    env.clock.advance(3601)
    assert await env.app.captcha.issue(GROUP, USER, "g", force=True) is Issue.SENT


async def test_captcha_ids_are_unpredictable(env):
    c = await _issued(env)
    assert len(c.id) >= 16
    assert len(set(c.options.split(","))) == 6


async def test_blocked_bot_user_forgotten(env):
    await env.app.repo.mark_started(USER)
    env.gw.blocked_dm.add(USER)
    assert await env.app.captcha.issue(GROUP, USER, "g") is Issue.NEED_START
    assert not await env.app.repo.has_started(USER)
