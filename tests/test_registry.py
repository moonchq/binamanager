import re

import pytest
from aiogram.methods import AnswerCallbackQuery, BanChatMember, EditMessageText, RestrictChatMember, SendMessage
from aiogram.types import MessageEntity

from bot import commands, help_docs
from bot.services.moderation import MOD_ACTIONS, parse

from . import test_e2e
from .test_buttons import _cb
from .test_e2e import ADMIN, GROUP, USER
from .test_moderation import _group_msg, _victim_message

world = test_e2e.world


@pytest.mark.parametrize("prefix", ["/", "!", "."])
@pytest.mark.parametrize("alias,spec", [(a, c) for a, c in commands.INDEX.items() if not c.owner_only])
def test_alias(prefix, alias, spec):
    line = prefix + "   ".join(alias.upper().split()) + "@TeStBot"
    assert commands.match(line, "testbot")[:3] == (spec, prefix, alias)
    assert commands.match(line + "?", "testbot")[3]
    assert not commands.match(line, "other")
    if spec.name in MOD_ACTIONS:
        assert parse(line, "testbot").action == spec.name
        assert parse(line + "?", "testbot").hint
    for scope, menu in (("private", commands.PRIVATE_BOT_COMMANDS), ("group", commands.GROUP_BOT_COMMANDS)):
        assert (spec.name in {m.command for m in menu}) == (spec.scope in ("all", scope))


def test_help():
    for spec in commands.COMMANDS:
        assert re.fullmatch("[a-z0-9_]{1,32}", spec.name)
        if spec.owner_only:
            assert not help_docs.search_all(spec.name)
            continue
        assert spec.description and len(spec.description) <= 256
        assert commands.match(commands.example(spec), "testbot")[0] == spec
        assert len(commands.card(spec, True)) < 1000
    assert help_docs.search_all("как снять мут")[0].key == help_docs.search_all("unmute")[0].key
    assert help_docs.search_all("антифлудд")[0].key == "flood"


@pytest.mark.parametrize(
    "term,seconds",
    [
        ("1ч30м", 5400),
        ("2д 5ч", 190800),
        ("1 час 30 минут", 5400),
        ("30сек", 30),
        ("30s", 30),
        ("15мин", 900),
        ("1день", 86400),
        ("1нед", 604800),
        ("1h30m", 5400),
        ("30", 108000),
    ],
)
def test_time(term, seconds):
    cmd = parse("!МУТ   " + term + " Спам   здесь\nСнова", "testbot")
    assert not cmd.error and cmd.duration == seconds and cmd.reason == "Спам   здесь\nСнова"


@pytest.mark.parametrize("term", ["-3д", "999999999999999999д", "0", "0м", "3s", "367d", "1ч0м", "30минутт"])
def test_invalid(term):
    assert parse("!мут " + term, "testbot").error


async def test_settings_and_rights(world):
    session, app, feed, _ = world
    data = f"pa:{GROUP}:prefix:dot:0"
    await feed(_cb(USER, data))
    assert "." in (await app.repo.get_group(GROUP)).command_prefixes
    for _ in range(2):
        await feed(_cb(ADMIN, data))
        assert "." not in (await app.repo.get_group(GROUP)).command_prefixes
    for n, line in enumerate(
        [".мут", "мут какой-то в чате", "бан это слишком", "!мут?", "/mute@other", "b", "!бан 123456789", "!мут 0м"]
    ):
        await feed(_group_msg(ADMIN, line, n + 100, reply=_victim_message()))
    await feed(
        _group_msg(
            ADMIN, "!бан", 200, reply=_victim_message(), entities=[MessageEntity(type="code", offset=0, length=4)]
        )
    )
    await feed(_group_msg(USER, "!m", 201, reply=_victim_message(user_id=99)))
    assert not session.of(BanChatMember) and not session.of(RestrictChatMember)
    await feed(_group_msg(ADMIN, "!m 30мин", 210, reply=_victim_message()))
    assert [r.user_id for r in session.of(RestrictChatMember)] == [USER]


async def test_all_catalog_buttons(world):
    session, _, feed, _ = world
    seen = set()
    for page in range((len(commands.PUBLIC) + 7) // 8):
        await feed(_cb(USER, f"catalog:{page}"))
        markup = session.of(EditMessageText)[-1].reply_markup
        for row in markup.inline_keyboard:
            for btn in row:
                assert len(btn.callback_data.encode()) <= 64
                if btn.callback_data.startswith("command:"):
                    name = btn.callback_data.split(":")[1]
                    seen.add(name)
                    for key in ("command", "aliases"):
                        count = len(session.of(EditMessageText))
                        await feed(_cb(USER, f"{key}:{name}"))
                        assert len(session.of(EditMessageText)) == count + 1
                        assert f"/{name}" in session.of(EditMessageText)[-1].rich_message.html
    assert seen == {c.name for c in commands.PUBLIC}
    count = len(session.of(EditMessageText))
    await feed(_cb(USER, "command:admin"))
    assert len(session.of(EditMessageText)) == count


async def test_list_paging(world):
    session, app, feed, _ = world
    for uid in range(21, 31):
        await app.repo.add_ban(GROUP, uid, "Имя", 0)
    await feed(_group_msg(ADMIN, "!баны", 111))
    data = session.of(SendMessage)[-1].reply_markup.inline_keyboard[0][0].callback_data
    await feed(_cb(USER, data, GROUP, "supergroup"))
    assert session.of(AnswerCallbackQuery)[-1].show_alert and not session.of(EditMessageText)
    await feed(_cb(ADMIN, data, GROUP, "supergroup"))
    assert "2/2" in session.of(EditMessageText)[-1].text


async def test_member_menu(world):
    session, _app, feed, _ = world
    await feed(_group_msg(ADMIN, "!кто", 300, reply=_victim_message()))
    current = session.of(SendMessage)[-1]
    for label in ("Мут", "30м", "Спам", "Подтвердить"):
        data = next(b.callback_data for row in current.reply_markup.inline_keyboard for b in row if b.text == label)
        assert len(data.encode()) <= 64
        await feed(_cb(USER, data, GROUP, "supergroup"))
        assert session.of(AnswerCallbackQuery)[-1].show_alert
        assert not session.of(RestrictChatMember)
        await feed(_cb(ADMIN, data, GROUP, "supergroup"))
        current = session.of(EditMessageText)[-1]
    await feed(_cb(ADMIN, data, GROUP, "supergroup"))
    assert [r.user_id for r in session.of(RestrictChatMember)] == [USER]


def data_buttons(markup):
    return [b.callback_data for row in markup.inline_keyboard for b in row if b.callback_data]


async def test_permission_screen_and_revoked_access(world):
    from bot.services.ranks import Rank

    session, app, feed, _ = world
    prefix = f"pa:{GROUP}:perm"
    await feed(_cb(ADMIN, prefix))
    from bot.services.ranks import PERMS

    sections = data_buttons(session.of(EditMessageText)[-1].reply_markup)
    shown = []
    for section in sections:
        if ":section:" in section:
            await feed(_cb(ADMIN, section))
            buttons = data_buttons(session.of(EditMessageText)[-1].reply_markup)
            assert prefix in buttons
            shown.extend(item.removeprefix(prefix + ":") for item in buttons if item.startswith(prefix + ":"))
    assert sorted(shown) == sorted(PERMS)
    await feed(_cb(ADMIN, prefix + ":section:mod"))
    assert prefix + ":mute" in data_buttons(session.of(EditMessageText)[-1].reply_markup)
    await feed(_cb(ADMIN, prefix + ":mute"))
    action = prefix + ":mute:1:2"
    assert action in data_buttons(session.of(EditMessageText)[-1].reply_markup)
    await feed(_cb(USER, action))
    assert await app.ranks.required(GROUP, "mute") == Rank.MODERATOR
    await feed(_cb(ADMIN, action))
    assert await app.ranks.required(GROUP, "unmute") == Rank.ADMIN
    await feed(_cb(ADMIN, prefix + ":mute:1:5"))
    assert await app.ranks.required(GROUP, "mute") == Rank.ADMIN
    await app.repo.set_rank(GROUP, USER, Rank.MODERATOR, ADMIN)
    for n, line in enumerate(["!мут 1ч", ".m 1h", "/silence 60m"]):
        await feed(_group_msg(USER, line, 320 + n, reply=_victim_message(user_id=99)))
    assert not session.of(RestrictChatMember)


async def test_help_categories_and_back(world):
    session, _, feed, _ = world
    await feed(_cb(USER, "help:home"))
    categories = [d for d in data_buttons(session.of(EditMessageText)[-1].reply_markup) if d.startswith("category:")]
    assert len(categories) == len(commands.CATEGORIES)
    seen = set()
    for category in categories:
        await feed(_cb(USER, category))
        items = data_buttons(session.of(EditMessageText)[-1].reply_markup)
        for data in items:
            if data.startswith("command:"):
                await feed(_cb(USER, data))
                seen.add(data.split(":")[1])
                assert category in data_buttons(session.of(EditMessageText)[-1].reply_markup)
    assert seen == {s.name for s in commands.PUBLIC}


async def test_panel_routes(world):
    session, _, feed, _ = world
    await feed(_cb(ADMIN, f"pn:{GROUP}"))
    main = data_buttons(session.of(EditMessageText)[-1].reply_markup)
    for data in main:
        if data in ("home:show", "pg"):
            continue
        n = len(session.of(EditMessageText))
        await feed(_cb(ADMIN, data))
        assert len(session.of(EditMessageText)) == n + 1, data
        items = data_buttons(session.of(EditMessageText)[-1].reply_markup)
        assert any(d in (f"pn:{GROUP}", f"pa:{GROUP}:home") for d in items), data
        back = next(d for d in items if d in (f"pn:{GROUP}", f"pa:{GROUP}:home"))
        await feed(_cb(ADMIN, back))
        assert main == data_buttons(session.of(EditMessageText)[-1].reply_markup)


async def test_subscription_callback(world):
    from .test_e2e import CHANNEL

    session, app, feed, _ = world
    await app.repo.update_group(GROUP, sub_enabled=True)
    for status, alert in (("left", True), ("member", False)):
        session.statuses[(CHANNEL, USER)] = status
        await feed(_cb(USER, "sub:check", GROUP, "supergroup"))
        assert bool(session.of(AnswerCallbackQuery)[-1].show_alert) == alert


async def test_stopall_during_collection(world, monkeypatch):
    import asyncio

    from bot.services.mentions import MemberCandidate

    _, app, feed, _ = world
    started, release = asyncio.Event(), asyncio.Event()

    async def collect(*args):
        started.set()
        await release.wait()
        return [MemberCandidate(user_id=USER, name="Вася", username=None)], 1, 1

    monkeypatch.setattr(app.mentions, "collect", collect)
    run = asyncio.create_task(app.mentions.summon(app.gw, await app.repo.get_group(GROUP), ADMIN, "Admin"))
    await asyncio.wait_for(started.wait(), 2)
    try:
        await feed(_group_msg(USER, "!стоппризыв", 600))
        assert not app.mentions._runs[GROUP][1].is_set()
        await feed(_group_msg(ADMIN, ".отменить призыв", 601))
    finally:
        release.set()
    result = await run
    assert result.sent == 0 and app.mentions.initiator(GROUP) is None


def test_telegraph_size():
    import json

    from bot.services.telegraph import build_content

    page = json.dumps(build_content("a" * 32, help_docs.SECTIONS), ensure_ascii=False, separators=(",", ":"))
    assert len(page.encode()) <= 64 * 1024
    assert all(f"/{s.name}," in page or f"/{s.name} " in page for s in commands.PUBLIC)


async def test_deadline_checked_again_after_floodwait(monkeypatch):
    from unittest.mock import AsyncMock

    from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter

    from bot import telegram_gateway as tg

    now = [1000]

    async def wait(seconds):
        now[0] += seconds

    monkeypatch.setattr(tg.time, "time", lambda: now[0])
    monkeypatch.setattr(tg.asyncio, "sleep", wait)
    middleware = tg.RateLimitMiddleware()
    method = BanChatMember(chat_id=GROUP, user_id=USER, until_date=1040)
    send = AsyncMock(side_effect=TelegramRetryAfter(method=method, message="wait", retry_after=10))
    with pytest.raises(TelegramBadRequest):
        await middleware(send, None, method)
    assert send.await_count == 1
    send = AsyncMock(return_value=True)
    assert await middleware(send, None, BanChatMember(chat_id=GROUP, user_id=USER))
    assert send.await_count == 1


async def test_short_ban_does_not_become_permanent(world):
    session, _, feed, _ = world
    await feed(_group_msg(ADMIN, "!бан 30с", 505, reply=_victim_message()))
    assert not session.of(BanChatMember)
    assert any("40 секунд" in x.text for x in session.of(SendMessage))


async def test_stale_callback_and_alias_return(world):
    session, _, feed, _ = world
    await feed(_cb(USER, "obsolete:action"))
    assert "устарел" in session.of(AnswerCallbackQuery)[-1].text
    await feed(_cb(USER, "command:mute:moderation"))
    keyboard = session.of(EditMessageText)[-1].reply_markup
    link = next(d for d in data_buttons(keyboard) if d.startswith("aliases:"))
    await feed(_cb(USER, link))
    assert "command:mute:moderation" in data_buttons(session.of(EditMessageText)[-1].reply_markup)
