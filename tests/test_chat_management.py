from aiogram.methods import BanChatMember, PinChatMessage, SendMessage, UnbanChatMember, UnpinChatMessage

from . import test_e2e
from .test_buttons import _cb
from .test_e2e import ADMIN, GROUP, USER

world = test_e2e.world


async def test_rules_and_permissions(world):
    session, app, feed, message = world
    await feed(message(GROUP, USER, "правила Чужой текст"))
    assert (await app.repo.get_group(GROUP)).rules_text is None
    await feed(message(GROUP, ADMIN, "Правила Уважайте друг друга\nТекст <b>"))
    await feed(message(GROUP, USER, "правила"))
    assert "Текст &lt;b&gt;" in session.of(SendMessage)[-1].text
    await feed(message(GROUP, ADMIN, "пк правила 5"))
    assert await app.ranks.required(GROUP, "rules") == 5
    await feed(message(GROUP, ADMIN, "-правила"))
    assert (await app.repo.get_group(GROUP)).rules_text is None


async def test_pin_and_unpin(world):
    session, _, feed, message = world
    await feed(message(GROUP, USER, "закрепить 42"))
    assert not session.of(PinChatMessage)
    reply = message(GROUP, USER, "Объявление")["message"]
    update = message(GROUP, ADMIN, "Закрепить")
    update["message"] = update["message"].model_copy(update={"reply_to_message": reply})
    await feed(update)
    assert session.of(PinChatMessage)[-1].message_id == reply.message_id
    await feed(message(GROUP, ADMIN, "открепить 42"))
    await feed(message(GROUP, ADMIN, "/unpin"))
    assert [call.message_id for call in session.of(UnpinChatMessage)] == [42, None]


async def test_cleanup_modes_and_protection(world, monkeypatch):
    session, app, feed, message = world
    now = app.repo.now()
    time = now - 3 * 86400
    monkeypatch.setattr(app.repo, "now", lambda: time)
    inactive, active, newcomer, trusted, moderator = (USER + i for i in range(1, 6))
    for member in (inactive, trusted, moderator):
        await app.repo.note_member(GROUP, member, "Давно не писал", wrote=True)
        session.statuses[(GROUP, member)] = "member"
    time = now
    session.statuses.update({(GROUP, active): "member", (GROUP, newcomer): "member"})
    await app.repo.note_member(GROUP, active, "Активный", wrote=True)
    await app.repo.note_member(GROUP, newcomer, "Новичок", joined_at=now)
    await app.repo.add_trusted(GROUP, trusted, ADMIN)
    await app.repo.set_rank(GROUP, moderator, 1, ADMIN)

    async def preview(command, expected):
        await feed(message(GROUP, ADMIN, command))
        response = session.of(SendMessage)[-1]
        assert f"· {expected}" in response.text
        return response.reply_markup.inline_keyboard[0][0].callback_data

    token = await preview("Кик неактив 2 дня", inactive)
    assert not session.of(UnbanChatMember)
    await feed(_cb(USER, token, GROUP, "supergroup"))
    assert not session.of(UnbanChatMember)
    await feed(_cb(ADMIN, token, GROUP, "supergroup"))
    await feed(_cb(ADMIN, token, GROUP, "supergroup"))
    calls = session.of(UnbanChatMember)
    assert [(call.user_id, call.only_if_banned) for call in calls] == [(inactive, False)]

    token = await preview("Кик актив 1 минута", active)
    session.statuses[(GROUP, active)] = "administrator"
    await feed(_cb(ADMIN, token, GROUP, "supergroup"))
    assert session.of(UnbanChatMember) == calls

    token = await preview("Кик новичков 1 час", newcomer)
    await feed(_cb(ADMIN, token, GROUP, "supergroup"))
    assert [call.user_id for call in session.of(UnbanChatMember)] == [inactive, newcomer]
    await feed(message(GROUP, ADMIN, "кик удалённых"))
    assert "Bot API" in session.of(SendMessage)[-1].text
    assert not session.of(BanChatMember)
    assert len(session.of(UnbanChatMember)) == 2
