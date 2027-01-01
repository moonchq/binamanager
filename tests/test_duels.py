from __future__ import annotations

import asyncio
from types import SimpleNamespace

from aiogram.methods import AnswerCallbackQuery, EditMessageReplyMarkup, EditMessageText, SendMessage, SendRichMessage

from bot import duel_store

from . import test_e2e
from .test_buttons import _cb
from .test_e2e import ADMIN, GROUP, USER

world = test_e2e.world


def _click(uid, data, mid):
    update = _cb(uid, data, GROUP, "supergroup")
    callback = update["callback_query"]
    update["callback_query"] = callback.model_copy(
        update={
            "message": callback.message.model_copy(update={"message_id": mid}),
        }
    )
    return update


def _button(method, name):
    return next(b.callback_data for row in method.reply_markup.inline_keyboard for b in row if b.text.endswith(name))


def _random(monkeypatch, bullets=(2, 4)):
    monkeypatch.setattr(
        duel_store,
        "_RANDOM",
        SimpleNamespace(
            sample=lambda *_: bullets,
            randrange=lambda *args: 0 if args == (2,) else 1,
        ),
    )


async def test_rulette_stake_spin_rematch_and_profile(world, monkeypatch):
    session, app, feed, message = world
    _random(monkeypatch)
    now = app.repo.now()
    monkeypatch.setattr(app.repo, "now", lambda: now)
    for uid in (USER, ADMIN):
        await app.repo.luna_credit(uid, 20, "test")
    reply = message(GROUP, ADMIN, "Играем")["message"]
    update = message(GROUP, USER, "РУССКАЯ РУЛЕТКА 5")
    update["message"] = update["message"].model_copy(
        update={"reply_to_message": reply, "is_topic_message": True, "message_thread_id": 88}
    )
    await feed(update)
    sent = session.of(SendRichMessage)[-1]
    assert "вызывает" in sent.rich_message.html
    invite = _button(sent, "Принять")
    duel_id = invite.split(":")[1]
    row = await app.repo.duels.get(duel_id)
    mid = row.message_id
    await feed(_click(USER, invite, mid))
    assert session.of(AnswerCallbackQuery)[-1].text == "⏳ Не твой ход"
    await feed(_click(ADMIN, invite, mid))
    await feed(_click(ADMIN, invite, mid))
    assert [await app.repo.luna_balance(uid) for uid in (USER, ADMIN)] == [15, 15]
    before = await app.repo.duels.get(duel_id)
    assert before.turn == 0 and before.bullets.bit_count() == 2
    spin = _button(session.of(EditMessageText)[-1], "Крутить")
    now += 20
    await feed(_click(USER, spin, mid))
    after = await app.repo.duels.get(duel_id)
    assert (after.turn, after.chamber, after.deadline, after.bullets) == (0, 1, before.deadline, before.bullets)
    assert "крутит барабан" in session.of(EditMessageText)[-1].rich_message.html
    await feed(_click(USER, spin, mid))
    await feed(_click(USER, _button(session.of(EditMessageText)[-1], "Стрелять"), mid))
    miss = session.of(SendRichMessage)[-1]
    assert "Щёлк" in miss.rich_message.html
    assert f'Ход: <a href="tg://user?id={ADMIN}"' in miss.rich_message.html
    second_mid = (await app.repo.duels.get(duel_id)).message_id
    assert second_mid != mid
    shot = _button(miss, "Стрелять")
    await feed(_click(ADMIN, shot, mid))
    assert session.of(AnswerCallbackQuery)[-1].text == "Кнопка устарела"
    await feed(_click(ADMIN, shot, second_mid))
    await feed(_click(ADMIN, shot, second_mid))
    victory = session.of(SendRichMessage)[-1]
    assert "Победил" in victory.rich_message.html
    assert [await app.repo.luna_balance(uid) for uid in (USER, ADMIN)] == [25, 15]
    assert await app.repo.duels.stats(USER) == (1, 0)
    assert await app.repo.duels.stats(ADMIN) == (0, 1)
    assert await app.repo.duels.stats(USER, GROUP) == (1, 0)
    assert await app.repo.duels.stats(USER, GROUP - 10) == (0, 0)
    assert len(session.of(SendRichMessage)) == 3
    assert all(call.message_thread_id == 88 for call in session.of(SendRichMessage))
    assert [call.message_id for call in session.of(EditMessageReplyMarkup)] == [mid, second_mid]
    assert all(call.reply_markup is None for call in session.of(EditMessageReplyMarkup))
    rematch = _button(victory, "Реванш")
    mid = (await app.repo.duels.get(duel_id)).message_id
    await feed(_click(ADMIN, rematch, mid))
    row = await app.repo.duels.get(duel_id)
    assert (row.first_id, row.second_id, row.status) == (ADMIN, USER, "invite")
    new_invite = _button(session.of(EditMessageText)[-1], "Принять")
    await feed(_click(ADMIN, new_invite, mid))
    assert session.of(AnswerCallbackQuery)[-1].text == "⏳ Не твой ход"
    await feed(message(GROUP, USER, "/me"))
    assert "Дуэль: 🏆 1 | 💀 0 | 📈 100%" in session.of(SendMessage)[-1].text
    assert session.of(SendMessage)[-1].ephemeral_message_parameters.receiver_user_id == USER
    await feed(message(USER, USER, "/me"))
    assert "🏆 1 | 💀 0 | 📈 100%" in session.of(SendRichMessage)[-1].rich_message.html


async def test_duel_timers_after_restart_and_concurrent_press(world, monkeypatch):
    _, app, _, _ = world
    _random(monkeypatch, bullets=(0, 1))
    now = app.repo.now()
    monkeypatch.setattr(app.repo, "now", lambda: now)
    store = app.repo.duels
    first, second = (USER, "Первый"), (ADMIN, "Второй")
    row = await store.create(GROUP, 10, first, second, 0)
    assert await store.create(GROUP, 10, (USER + 1, "Третий"), second, 0) is None
    await store.bind(row.id, 100)
    now += 120
    await app.duels.expire()
    assert (await store.get(row.id)).event == "expired"
    row = await store.create(GROUP, 10, first, second, 0)
    await store.bind(row.id, 101)
    await store.move(row.id, GROUP, 10, action="accept", user_id=ADMIN, revision=0, message_id=101)
    now += 60
    await asyncio.gather(
        app.duels.expire(),
        store.move(row.id, GROUP, 10, action="shoot", user_id=USER, revision=1, message_id=101),
    )
    final = await store.get(row.id)
    assert final.event == "hit" and final.automatic and final.revision == 2
    assert await store.stats(ADMIN) == (1, 0)
    assert await store.stats(USER) == (0, 1)


async def test_duel_unavailable_and_refund(world, monkeypatch):
    session, app, feed, message = world
    _random(monkeypatch)
    await feed(message(GROUP, USER, "рр"))
    assert session.of(SendMessage)[-1].text == "Ответь на сообщение соперника"
    store = app.repo.duels
    first, second = (USER, "Первый"), (ADMIN, "Второй")
    await app.repo.luna_credit(USER, 10, "test")
    row = await store.create(GROUP, 11, first, second, 10)
    await store.bind(row.id, 200)
    await store.move(row.id, GROUP, 11, action="accept", user_id=ADMIN, revision=0, message_id=200)
    assert (await store.get(row.id)).event == "low_balance"
    assert await app.repo.luna_balance(USER) == 10
    await app.repo.luna_credit(ADMIN, 10, "test")
    row = await store.create(GROUP, 11, first, second, 10)
    await store.bind(row.id, 201)
    await store.move(row.id, GROUP, 11, action="accept", user_id=ADMIN, revision=0, message_id=201)
    assert await app.repo.luna_balance(USER) == await app.repo.luna_balance(ADMIN) == 0
    await asyncio.gather(store.abandon(row.id, GROUP, 1), store.abandon(row.id, GROUP, 1))
    assert await app.repo.luna_balance(USER) == await app.repo.luna_balance(ADMIN) == 10
    assert await store.stats(USER) == (0, 0)


async def test_owner_can_read_emoji_and_apply_a_sticker_set(world, monkeypatch):
    from aiogram.methods import GetStickerSet
    from aiogram.types import MessageEntity

    from bot.duel_emojis import KEY

    session, app, feed, message = world
    app.perms.owner_ids = frozenset({ADMIN})
    incoming = message(ADMIN, ADMIN, "💥")
    incoming["message"] = incoming["message"].model_copy(
        update={
            "entities": [MessageEntity(type="custom_emoji", offset=0, length=2, custom_emoji_id="999001")],
        }
    )
    await feed(message(USER, USER, "/emojiid"))
    assert not session.of(SendMessage)
    await feed(message(ADMIN, ADMIN, "/emojiid"))
    await feed(incoming)
    assert "999001" in session.of(SendMessage)[-1].text

    original = session.make_request

    async def stickers(bot, method, timeout=None):
        if isinstance(method, GetStickerSet):
            assert method.name == "TestPack"
            return SimpleNamespace(
                stickers=[
                    SimpleNamespace(emoji="💥", custom_emoji_id="999001"),
                    SimpleNamespace(emoji="🏆", custom_emoji_id="999002"),
                    SimpleNamespace(emoji="⏰️", custom_emoji_id="999003"),
                    SimpleNamespace(emoji="🔫", custom_emoji_id=None),
                ]
            )
        return await original(bot, method, timeout)

    monkeypatch.setattr(session, "make_request", stickers)
    await feed(message(ADMIN, ADMIN, "/emojiid pack https://t.me/addemoji/TestPack"))
    assert await app.repo.kv_get(KEY) is None
    preview = session.of(SendRichMessage)[-1].rich_message.html
    assert '<tg-emoji emoji-id="999001">💥</tg-emoji>' in preview
    assert "🔫 Вызов" in preview
    await feed(message(ADMIN, ADMIN, "/emojiid save TestPack"))
    icons = await app.duels.icons()
    label, custom = icons.button("blast", "Стрелять")
    assert label == "Стрелять" and custom.id == "999001"
    assert icons.button("challenge", "Вызов") == ("🔫 Вызов", None)


async def test_sqlite_backfills_finished_duel_once(tmp_path, monkeypatch):
    from bot.database import create_engine, make_sessionmaker
    from bot.repository import Repository

    _random(monkeypatch, bullets=(0, 1))
    url = f"sqlite+aiosqlite:///{tmp_path / 'old_duels.db'}"
    engine = await create_engine(url)
    try:
        repo = Repository(make_sessionmaker(engine))
        await repo.register_group(GROUP, "Чат")
        row = await repo.duels.create(GROUP, 10, (USER, "Первый"), (ADMIN, "Второй"), 0)
        await repo.duels.bind(row.id, 100)
        await repo.duels.move(row.id, GROUP, 10, action="accept", user_id=ADMIN, revision=0, message_id=100)
        await repo.duels.move(row.id, GROUP, 10, action="shoot", user_id=USER, revision=1, message_id=100)
        async with engine.begin() as conn:
            await conn.exec_driver_sql("DROP TABLE duel_chat_stats")
    finally:
        await engine.dispose()
    for _ in range(2):
        restored = await create_engine(url)
        try:
            repo = Repository(make_sessionmaker(restored))
            assert await repo.duels.stats(ADMIN, GROUP) == (1, 0)
            assert await repo.duels.stats(USER, GROUP) == (0, 1)
            assert await repo.duels.stats(ADMIN) == (1, 0)
        finally:
            await restored.dispose()
