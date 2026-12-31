"""Пункт 10 ТЗ: настройки сохраняются после перезапуска."""

from __future__ import annotations

from bot.services.guard import Verdict

from .conftest import ADMIN, CHANNEL, GROUP, USER, FakeClock, FakeGateway, make_app


async def test_10_settings_survive_restart(env):
    repo = env.app.repo
    await repo.update_group(
        GROUP, sub_enabled=False, flood_window=20, captcha_threshold=5, mute_threshold=9, mute_minutes=60
    )
    await repo.add_trusted(GROUP, 555, ADMIN)
    await repo.mark_started(USER)
    await repo.set_flood_state(GROUP, USER, "suspicious")
    await repo.add_punishment(GROUP, USER, "mute", "test", 60)
    await env.app._engine.dispose()

    # «Перезапуск»: новый движок, новый репозиторий, пустые кэши.
    app2 = await make_app(env.db_url, FakeGateway(), FakeClock())
    try:
        g = await app2.repo.get_group(GROUP)
        assert (g.sub_enabled, g.flood_window, g.captcha_threshold, g.mute_threshold, g.mute_minutes) == (
            False,
            20,
            5,
            9,
            60,
        )
        assert [r.chat_id for r in await app2.repo.list_resources(GROUP)] == [CHANNEL]
        assert await app2.repo.is_trusted(GROUP, 555)
        assert await app2.repo.has_started(USER)
        assert await app2.repo.get_flood_state(GROUP, USER) == "suspicious"
        assert await app2.repo.count_punishments(GROUP, "mute") == 1
        # Состояние «подозрительный» продолжает действовать после рестарта.
        assert await app2.guard.handle(env.incoming()) is Verdict.RESTRICTED
    finally:
        await app2._engine.dispose()
        # фикстура закроет свой движок повторно — это безопасно
