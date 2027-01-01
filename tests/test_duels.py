from __future__ import annotations

import asyncio
from types import SimpleNamespace

from aiogram.methods import AnswerCallbackQuery, EditMessageText, SendMessage, SendRichMessage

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
    return next(b.callback_data for row in method.reply_markup.inline_keyboard for b in row if b.text == name)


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
    update["message"] = update["message"].model_copy(update={"reply_to_message": reply})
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
    assert "Щёлк" in session.of(EditMessageText)[-1].rich_message.html
    shot = _button(session.of(EditMessageText)[-1], "Стрелять")
    await feed(_click(ADMIN, shot, mid))
    await feed(_click(ADMIN, shot, mid))
    assert "Победил" in session.of(EditMessageText)[-1].rich_message.html
    assert [await app.repo.luna_balance(uid) for uid in (USER, ADMIN)] == [25, 15]
    assert await app.repo.duels.stats(USER) == (1, 0)
    assert await app.repo.duels.stats(ADMIN) == (0, 1)
    assert len(session.of(SendRichMessage)) == 1
    assert all(call.message_id == mid for call in session.of(EditMessageText))
    rematch = _button(session.of(EditMessageText)[-1], "Реванш")
    await feed(_click(ADMIN, rematch, mid))
    row = await app.repo.duels.get(duel_id)
    assert (row.first_id, row.second_id, row.status) == (ADMIN, USER, "invite")
    new_invite = _button(session.of(EditMessageText)[-1], "Принять")
    await feed(_click(ADMIN, new_invite, mid))
    assert session.of(AnswerCallbackQuery)[-1].text == "⏳ Не твой ход"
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
