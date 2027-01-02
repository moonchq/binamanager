from __future__ import annotations

from aiogram import Bot, Dispatcher
from aiogram.methods import (
    BanChatMember,
    CopyMessage,
    CopyMessages,
    DeleteMessages,
    EditMessageText,
    SendMessage,
    SendRichMessage,
)
from aiogram.types import MessageId, Update

from bot.__main__ import build_dispatcher
from bot.handlers.owner_ops import _options
from bot.models import OwnerBroadcast
from bot.services.owner_broadcasts import maintenance, send_next

from . import test_e2e
from .test_buttons import _cb
from .test_e2e import ADMIN, GROUP, USER

world = test_e2e.world
MAIN_ID = 123456


def configure(app):
    app.panel_owner_id, app.panel_bot_id = USER, MAIN_ID


def data(call, label):
    return next(b.callback_data for row in call.reply_markup.inline_keyboard for b in row if b.text.startswith(label))


async def test_owner_panel_silent_for_outsiders_and_personal_bots(world):
    session, app, feed, message = world
    configure(app)
    await feed(message(ADMIN, ADMIN, "/a"))
    await feed(_cb(ADMIN, f"oa:flag:{GROUP}:ads.off"))
    await feed(_cb(USER, f"oa:flag:{GROUP}:ads.off"))
    assert not session.of(SendMessage) and not session.of(EditMessageText)
    assert (await app.repo.get_group(GROUP)).ads_enabled
    dp: Dispatcher = build_dispatcher(clone_routers=True)
    assert {"owner_ops", "owner_panel"}.isdisjoint(router.name for router in dp.sub_routers)
    personal = Bot("654321:TEST", session=session)
    await dp.feed_update(personal, Update(update_id=8001, **message(USER, USER, "/a")), app=app)
    await dp.feed_update(personal, Update(update_id=8002, **_cb(USER, "oa:home")), app=app)
    assert not session.of(SendRichMessage) and not session.of(EditMessageText)
    await feed(message(USER, USER, "/a"))
    assert "Панель владельца" in session.of(SendRichMessage)[-1].rich_message.html


async def test_creator_grant_forgery_revocation_and_expiry(world):
    session, app, feed, message = world
    configure(app)
    target = 123456789
    for uid in (USER, target):
        session.statuses[(GROUP, uid)] = "member"
    now = app.repo.now()
    app.repo.now = lambda: now
    await feed(message(USER, USER, "/a"))
    await feed(_cb(USER, f"oa:flag:{GROUP}:ads.off"))

    async def delegated_ban():
        await feed(message(GROUP, USER, f",бан {target} проверка"))

    await delegated_ban()
    assert not session.of(BanChatMember)
    assert (await app.repo.get_group(GROUP)).ads_enabled
    await feed(_cb(USER, "oa:access"))
    assert "Доступ к группам" in session.of(EditMessageText)[-1].rich_message.html
    session.chats[GROUP] = ("supergroup", "Группа", None)
    session.statuses[(GROUP, MAIN_ID)] = "administrator"
    await feed(_cb(USER, f"oa:group:{GROUP}"))
    assert "требуется согласие" in session.of(EditMessageText)[-1].text
    await feed(_cb(USER, f"oa:request:{GROUP}"))
    await feed(_cb(USER, f"oa:group:{GROUP}"))
    assert "ждёт решения создателя" in session.of(EditMessageText)[-1].text
    req = next(call for call in reversed(session.of(SendMessage)) if call.chat_id == GROUP)
    assert req.ephemeral_message_parameters.receiver_user_id == ADMIN
    button = data(req, "Разрешить")
    await feed(_cb(USER, button, GROUP, "supergroup"))
    await feed(_cb(ADMIN, "ga:active:" + "0" * 24, GROUP, "supergroup"))
    await feed(_cb(ADMIN, button, GROUP - 10, "supergroup"))
    assert (await app.repo.owner.access(GROUP)).status == "pending"
    await feed(_cb(ADMIN, button, GROUP, "supergroup"))
    assert (await app.repo.owner.access(GROUP)).status == "active"
    rev = data(next(call for call in reversed(session.of(SendMessage)) if call.chat_id == GROUP), "Отозвать")
    await feed(_cb(USER, f"oa:flag:{GROUP}:ads.off"))
    assert not (await app.repo.get_group(GROUP)).ads_enabled
    await delegated_ban()
    assert len(session.of(BanChatMember)) == 1
    await feed(_cb(ADMIN, rev, GROUP, "supergroup"))
    await feed(_cb(USER, f"oa:flag:{GROUP}:ads.on"))
    await delegated_ban()
    assert len(session.of(BanChatMember)) == 1
    assert not (await app.repo.get_group(GROUP)).ads_enabled
    await feed(_cb(USER, f"oa:request:{GROUP}"))
    req = next(call for call in reversed(session.of(SendMessage)) if call.chat_id == GROUP)
    await feed(_cb(ADMIN, data(req, "Разрешить"), GROUP, "supergroup"))
    now += 86400
    await feed(_cb(USER, f"oa:flag:{GROUP}:ads.on"))
    await delegated_ban()
    assert len(session.of(BanChatMember)) == 1
    assert not (await app.repo.get_group(GROUP)).ads_enabled
    actions = [row.action for row in await app.repo.owner.audit_rows(GROUP, 0)]
    assert "revoked" in actions and any("через запятую" in action for action in actions)
    await feed(message(GROUP, ADMIN, "/bina_access"))
    assert "Журнал доступа" in session.of(SendMessage)[-1].text


async def test_timed_luna_never_overdraws(world):
    _, app, _, _ = world
    now = app.repo.now()
    app.repo.now = lambda: now
    await app.repo.owner.luna(USER, 20, 60, "grant")
    assert await app.repo.owner.luna(USER, -21, 0, "bad") is False
    assert await app.repo.luna_debit(USER, 5, "test")
    now += 60
    await app.repo.owner.reverse_luna()
    assert await app.repo.luna_balance(USER) == 15
    await app.repo.luna_credit(USER, 5, "test")
    now += 3600
    await app.repo.owner.reverse_luna()
    await app.repo.owner.reverse_luna()
    assert await app.repo.luna_balance(USER) == 0


async def test_broadcast_copies_and_resumes_after_uncertain_delivery(world, monkeypatch):
    session, app, _, _ = world
    configure(app)
    bot = Bot("123456:TEST", session=session)
    old = session.make_request

    async def telegram(current, method, timeout=None):
        if isinstance(method, (CopyMessage, CopyMessages, DeleteMessages)):
            session.calls.append(method)
            if isinstance(method, CopyMessage):
                return MessageId(message_id=500)
            if isinstance(method, CopyMessages):
                return [MessageId(message_id=600), MessageId(message_id=601)]
            return True
        return await old(current, method, timeout)

    monkeypatch.setattr(session, "make_request", telegram)
    now = app.repo.now()
    app.repo.now = lambda: now
    store = app.repo.owner
    await app.repo.mark_started(ADMIN)
    single = OwnerBroadcast(
        id="a" * 24,
        owner_id=USER,
        bot_id=bot.id,
        audience="all",
        source_ids=[30],
        buttons=[["Детали", "https://example.com"]],
        due_at=now,
        repeat_seconds=3600,
        delete_seconds=60,
        pin=False,
        status="scheduled",
        cycle=0,
    )
    await store.add_broadcast(single)
    await send_next(app, bot, USER)
    sent = session.of(CopyMessage)
    assert {call.chat_id for call in sent} == {GROUP, ADMIN}
    assert sent[0].reply_markup.inline_keyboard[0][0].url == "https://example.com"
    assert (await store.broadcast(single.id, USER, bot.id)).due_at == now + 3600
    now += 60
    await maintenance(app, bot, USER)
    assert len(session.of(DeleteMessages)) == 2

    album = OwnerBroadcast(
        id="b" * 24,
        owner_id=USER,
        bot_id=bot.id,
        audience="all",
        source_ids=[40, 41],
        buttons=[],
        due_at=now,
        repeat_seconds=0,
        delete_seconds=0,
        pin=False,
        status="scheduled",
        cycle=0,
    )
    await store.add_broadcast(album)
    current = await store.next_broadcast(USER, bot.id)
    assert (await store.claim_delivery(current)).chat_id == GROUP
    await store.recover_deliveries(USER, bot.id)
    await send_next(app, bot, USER)
    assert len(session.of(CopyMessages)) == 1 and session.of(CopyMessages)[0].chat_id == ADMIN
    assert (await store.broadcast(album.id, USER, bot.id)).status == "done"
    assert "результат неизвестен — 1" in session.of(SendMessage)[-1].text
    assert await store.cancel_broadcast(single.id, ADMIN, bot.id) is False
    assert await store.cancel_broadcast(single.id, USER, bot.id) is True


def test_schedule_parses_local_timezone_and_rejects_album_buttons():
    config = _options("все | 2030-01-02 12:00 | неделя | да | 120\nСайт | https://example.com", False, 0)
    assert config["due_at"] == 1893567600
    assert config["repeat_seconds"] == 604800 and config["delete_seconds"] == 7200
    assert _options("лс | сейчас | нет | нет | 0\nСайт | https://example.com", True, 0) is None
    assert _options("лс | сейчас | нет | нет | 0\nСайт | javascript:alert(1)", False, 0) is None


async def test_user_directory_searches_group_names_and_known_ids(world):
    _, app, _, _ = world
    await app.repo.note_member(GROUP, 1133, "Анастасия Луна", username="LunaPerson")
    assert (await app.repo.owner.directory("анастасия"))[0].uid == 1133
    assert (await app.repo.owner.directory("@LUNAPERSON"))[0].uid == 1133
    assert (await app.repo.owner.directory("1133"))[0].uid == 1133
    assert await app.repo.owner.directory("9" * 30) == []


async def test_temporary_admin_rights_are_bounded_and_revoked(world, monkeypatch):
    from aiogram.methods import GetChatMember, PromoteChatMember
    from aiogram.types import User

    session, app, feed, message = world
    configure(app)
    session.statuses[(GROUP, USER)] = "member"
    previous = session.make_request

    async def telegram(bot, method, timeout=None):
        if isinstance(method, GetChatMember) and method.user_id == MAIN_ID:
            return test_e2e._admin(User(id=MAIN_ID, first_name="Bina", is_bot=True)).model_copy(
                update={"can_promote_members": True, "can_pin_messages": True, "can_manage_topics": False}
            )
        if isinstance(method, PromoteChatMember):
            session.calls.append(method)
            active = bool(method.can_delete_messages or method.can_pin_messages)
            session.statuses[(GROUP, USER)] = "administrator" if active else "member"
            return True
        if (
            isinstance(method, GetChatMember)
            and method.user_id == USER
            and session.statuses[(GROUP, USER)] == "administrator"
        ):
            return test_e2e._admin(User(id=USER, first_name="Пользователь", is_bot=False)).model_copy(
                update={"can_be_edited": True}
            )
        return await previous(bot, method, timeout)

    monkeypatch.setattr(session, "make_request", telegram)
    await feed(message(USER, USER, "/a"))
    await feed(_cb(USER, f"oa:request:{GROUP}"))
    request = next(call for call in reversed(session.of(SendMessage)) if call.chat_id == GROUP)
    await feed(_cb(ADMIN, data(request, "Разрешить"), GROUP, "supergroup"))
    revoke = data(next(call for call in reversed(session.of(SendMessage)) if call.chat_id == GROUP), "Отозвать")
    await feed(_cb(USER, f"oa:promote:{GROUP}"))
    confirmation = data(session.of(EditMessageText)[-1], "Подтвердить")
    await feed(_cb(USER, confirmation))
    issued = session.of(PromoteChatMember)[-1]
    assert issued.can_pin_messages and not issued.can_promote_members and not issued.can_manage_topics
    assert (await app.repo.owner.access(GROUP)).admin_issued
    await feed(_cb(ADMIN, revoke, GROUP, "supergroup"))
    demoted = session.of(PromoteChatMember)[-1]
    assert not any(getattr(demoted, name) for name in PromoteChatMember.model_fields if name.startswith("can_"))
    grant = await app.repo.owner.access(GROUP)
    assert not grant.admin_issued and grant.status == "revoked"


async def test_luna_wizard_amount_term_and_confirmation(world):
    session, app, feed, message = world
    configure(app)
    await app.repo.mark_started(ADMIN, "Алекс", "alex")
    await feed(message(USER, USER, "/a"))
    await feed(_cb(USER, "oa:luna"))
    await feed(message(USER, USER, "@alex"))
    card = session.of(SendMessage)[-1]
    await feed(_cb(USER, data(card, "Выдать Luna")))
    await feed(message(USER, USER, "100"))
    term = session.of(SendMessage)[-1]
    await feed(_cb(USER, data(term, "7 дней")))
    confirm = data(session.of(EditMessageText)[-1], "Подтвердить")
    assert await app.repo.luna_balance(ADMIN) == 0
    await feed(_cb(USER, confirm))
    await feed(_cb(USER, confirm))
    assert await app.repo.luna_balance(ADMIN) == 100
    await feed(_cb(USER, "oa:lunaop:take:" + str(ADMIN)))
    await feed(message(USER, USER, "15"))
    current = session.of(SendMessage)[-1]
    await feed(_cb(USER, data(term, "7 дней")))
    assert await app.repo.luna_balance(ADMIN) == 100
    await feed(_cb(USER, data(current, "Без срока")))
    await feed(_cb(USER, data(session.of(EditMessageText)[-1], "Подтвердить")))
    assert await app.repo.luna_balance(ADMIN) == 85
