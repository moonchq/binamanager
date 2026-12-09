"""Пункты 1–5, 9 ТЗ: обязательная подписка, исключения, независимость групп."""

from __future__ import annotations

from bot.services.guard import Verdict

from .conftest import ADMIN, CHANNEL, CHANNEL2, GROUP, GROUP2, USER, BOT_ID


async def test_1_subscribed_user_can_write(env):
    env.gw.set_status(CHANNEL, USER, "member")
    assert await env.send() is Verdict.OK
    assert env.gw.deleted == []


async def test_2_unsubscribed_user_cannot_write(env):
    verdict = await env.send()
    assert verdict is Verdict.BLOCKED_SUB
    assert env.gw.deleted == [(GROUP, 1)]
    # Уведомление в группу с кнопкой на канал.
    notices = env.gw.sent_to(GROUP)
    assert len(notices) == 1
    _, text, kb = notices[0]
    assert "подпишитесь" in text
    assert kb.inline_keyboard[0][0].url == "https://t.me/chan"
    # Нет кнопки «Проверить подписку».
    assert all(b.callback_data is None for row in kb.inline_keyboard for b in row)


async def test_3_next_message_passes_after_subscribing(env):
    assert await env.send() is Verdict.BLOCKED_SUB
    env.gw.set_status(CHANNEL, USER, "member")
    env.clock.advance(5)  # отрицательный кэш (3 с) истёк
    assert await env.send() is Verdict.OK


async def test_3b_subscription_event_resets_cache_immediately(env):
    assert await env.send() is Verdict.BLOCKED_SUB
    env.gw.set_status(CHANNEL, USER, "member")
    env.app.subs.invalidate(CHANNEL, USER)  # пришло событие chat_member
    assert await env.send() is Verdict.OK


async def test_4_next_message_blocked_after_unsubscribing(env):
    env.gw.set_status(CHANNEL, USER, "member")
    assert await env.send() is Verdict.OK
    env.gw.set_status(CHANNEL, USER, "left")
    # С событием chat_member — сразу.
    env.app.subs.invalidate(CHANNEL, USER)
    assert await env.send() is Verdict.BLOCKED_SUB


async def test_4b_unsubscribe_without_event_detected_after_cache_ttl(env):
    env.gw.set_status(CHANNEL, USER, "member")
    assert await env.send() is Verdict.OK
    env.gw.set_status(CHANNEL, USER, "left")
    env.clock.advance(31)  # SUB_CACHE_TTL = 30
    assert await env.send() is Verdict.BLOCKED_SUB


async def test_5_admins_must_subscribe_too(env):
    # Админ не подписан — его сообщение удаляется, как у всех.
    assert await env.send(user_id=ADMIN) is Verdict.BLOCKED_SUB
    assert env.gw.deleted == [(GROUP, 1)]
    env.gw.set_status(CHANNEL, ADMIN, "member")
    env.clock.advance(5)
    assert await env.send(user_id=ADMIN) is Verdict.OK


async def test_5b_ranked_staff_must_subscribe_too(env):
    from bot.services.ranks import Rank
    await env.app.repo.set_rank(GROUP, USER, Rank.MODERATOR, ADMIN, name="Мод")
    assert await env.send() is Verdict.BLOCKED_SUB


async def test_trusted_users_are_exempt(env):
    await env.app.repo.add_trusted(GROUP, USER, ADMIN)
    assert await env.send() is Verdict.EXEMPT


async def test_restricted_but_member_counts_as_subscribed(env):
    from bot.telegram_gateway import MemberInfo

    async def restricted_member(chat_id, user_id):
        return MemberInfo(status="restricted", is_member=True, is_admin=False)

    env.gw.get_member = restricted_member  # type: ignore[method-assign]
    assert await env.send() is Verdict.OK


async def test_9_groups_are_independent(env):
    repo = env.app.repo
    env.gw.set_status(GROUP2, BOT_ID, "administrator")
    await repo.register_group(GROUP2, "Вторая")
    await repo.add_resource(GROUP2, CHANNEL2, "channel", "Канал 2", "https://t.me/chan2", ADMIN)
    await repo.update_group(GROUP2, flood_enabled=False, captcha_threshold=3)
    await repo.add_trusted(GROUP2, 77, ADMIN)

    env.gw.set_status(CHANNEL, USER, "member")  # подписан только на ресурс первой группы
    assert await env.send(group_id=GROUP) is Verdict.OK
    assert await env.send(group_id=GROUP2) is Verdict.BLOCKED_SUB

    g1, g2 = await repo.get_group(GROUP), await repo.get_group(GROUP2)
    assert (g1.flood_enabled, g1.captcha_threshold) == (True, 8)
    assert (g2.flood_enabled, g2.captcha_threshold) == (False, 3)
    assert await repo.is_trusted(GROUP2, 77) and not await repo.is_trusted(GROUP, 77)
    assert [r.chat_id for r in await repo.list_resources(GROUP)] == [CHANNEL]
    assert [r.chat_id for r in await repo.list_resources(GROUP2)] == [CHANNEL2]


async def test_disabled_subscription_check(env):
    await env.app.repo.update_group(GROUP, sub_enabled=False)
    assert await env.send() is Verdict.OK


async def test_unmanaged_group_is_ignored(env):
    assert await env.send(group_id=-100555) is Verdict.UNMANAGED
    assert env.gw.member_calls == 0


async def test_notices_are_rate_limited(env):
    for _ in range(5):
        assert await env.send() is Verdict.BLOCKED_SUB
        env.clock.advance(4)
    # 5 удалений, но одно уведомление (пауза 120 с на пользователя).
    assert len(env.gw.deleted) == 5
    assert len(env.gw.sent_to(GROUP)) == 1
    env.clock.advance(121)
    await env.send()
    assert len(env.gw.sent_to(GROUP)) == 2


async def test_group_wide_notice_limit(env):
    await env.send(user_id=50)
    await env.send(user_id=51)  # другой пользователь в пределах 10 с — без нового уведомления
    assert len(env.gw.sent_to(GROUP)) == 1


async def test_unavailable_resource_does_not_punish_users(env):
    env.gw.unavailable.add(CHANNEL)
    await env.app.repo.mark_started(ADMIN)
    assert await env.send() is Verdict.OK
    res = (await env.app.repo.list_resources(GROUP))[0]
    assert res.error
    # Администратор, добавивший ресурс, получил предупреждение в личку.
    assert any("Не удаётся проверить" in t for _, t, _ in env.gw.sent_to(ADMIN))


async def test_no_dm_to_users_who_never_started(env):
    await env.send()
    assert env.gw.sent_to(USER) == []
