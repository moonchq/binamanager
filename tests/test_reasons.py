"""Причины наказаний (в том числе с новой строки), срок предупреждения,
причины в «варны», предлисте, банлисте и мутлисте."""

from __future__ import annotations

from bot import texts
from bot.services.moderation import WARN_DEFAULT, parse

from .conftest import ADMIN, GROUP, USER


def test_reason_on_next_line():
    cmd = parse("мут 1ч\nспам", "bot")
    assert (cmd.duration, cmd.reason) == (3600, "спам")
    cmd = parse("бан 10д\nреклама блогера", "bot")
    assert (cmd.duration, cmd.reason) == (864000, "реклама блогера")
    cmd = parse("пред\nмат", "bot")
    assert (cmd.action, cmd.duration, cmd.reason) == ("warn", None, "мат")
    cmd = parse("мут @alex 30м\nфлуд", "bot")
    assert (cmd.username, cmd.duration, cmd.reason) == ("alex", 1800, "флуд")


def test_warn_term_and_na():
    cmd = parse("пред на 7 дней\nмат", "bot")
    assert (cmd.duration, cmd.reason) == (7 * 86400, "мат")
    assert parse("варн 12ч оффтоп", "bot").duration == 12 * 3600
    assert parse("мут на 30 минут", "bot").duration == 1800
    # У предупреждения число без единицы — не срок, а часть причины.
    cmd = parse("пред 2 раза флудил", "bot")
    assert (cmd.duration, cmd.reason) == (None, "2 раза флудил")
    cmd = parse("пред на этой неделе спамил", "bot")
    assert (cmd.duration, cmd.reason) == (None, "на этой неделе спамил")


def test_new_aliases():
    assert parse("замьютить 1ч", "bot").action == "mute"
    assert parse("варнуть спам", "bot").action == "warn"


async def test_warn_expires_after_its_term(env):
    repo, now = env.app.repo, int(env.clock())
    await repo.add_warn(GROUP, USER, ADMIN, "мат", "Иван", seconds=7 * 86400)
    await repo.add_warn(GROUP, USER, ADMIN, "спам", "Иван")
    assert len(await repo.active_warns(GROUP, USER, now)) == 2
    env.clock.advance(8 * 86400)
    left = await repo.active_warns(GROUP, USER, int(env.clock()))
    assert [w.reason for w in left] == ["спам"]
    env.clock.advance(WARN_DEFAULT)
    assert await repo.active_warns(GROUP, USER, int(env.clock())) == []


async def test_old_warns_without_term_live_30_days(env):
    from sqlalchemy import update

    from bot.models import Warn

    repo, now = env.app.repo, int(env.clock())
    await repo.add_warn(GROUP, USER, ADMIN, "старое", "Иван")
    async with repo._sm() as s, s.begin():  # запись из прошлой версии: until не заполнен
        await s.execute(update(Warn).values(until=None))
    assert len(await repo.active_warns(GROUP, USER, now + 29 * 86400)) == 1
    assert await repo.active_warns(GROUP, USER, now + 31 * 86400) == []


async def test_reasons_shown_in_lists(env):
    repo = env.app.repo
    await repo.add_warn(GROUP, USER, ADMIN, "мат", "Иван")
    env.clock.advance(60)
    await repo.add_warn(GROUP, USER, ADMIN, "спам", "Иван")
    now = int(env.clock())
    text = texts.warnlist(await repo.warned_members(GROUP, now), 3)
    assert "спам; мат" in text
    mine = texts.warns_list("Иван", await repo.active_warns(GROUP, USER, now), 3, now)
    assert "1. мат · ещё 30 дней" in mine and "2. спам" in mine
    await repo.add_ban(GROUP, USER, "Иван", 0, "реклама блогера", ADMIN)
    assert "реклама блогера" in texts.banlist(await repo.active_bans(GROUP), now)
    await repo.add_mute(GROUP, USER, "Иван", now + 3600, "", ADMIN)
    assert "без причины" in texts.mutelist(await repo.active_mutes(GROUP), now)
