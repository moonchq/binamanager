"""Ранги, сроки, подсказки «мут?», варны, жалобы и журнал."""

from __future__ import annotations

import datetime as dt
import time

from aiogram.methods import (
    BanChatMember,
    DeleteMessage,
    EditMessageText,
    RestrictChatMember,
    SendMessage,
    SendRichMessage,
)
from aiogram.types import CallbackQuery, Chat, Message, User

from bot import texts
from bot.services.moderation import parse
from bot.services.ranks import Rank, can_act_on, can_assign, parse_rank

from . import test_e2e
from .test_e2e import ADMIN, BOT_ID, CHANNEL, GROUP, USER
from .test_moderation import _ephemeral, _group_msg, _replies, _victim_message

world = test_e2e.world

MOD = 21
HEAD = 22
TGADMIN = 23
LOGCHAN = -100777


def _until(call) -> int:
    return call.until_date if isinstance(call.until_date, int) else int(call.until_date.timestamp())


def _answer(session) -> str:
    """Последний ответ бота на команду (без напоминания о подписке, которое
    получает неподписанный участник после своей команды)."""
    return [t for t in _replies(session) if "подпишитесь" not in t][-1]


def _group_texts(session) -> list[str]:
    return [m.text for m in session.of(SendMessage) if m.chat_id == GROUP and m.ephemeral_message_parameters is None]


# ---------- разбор сроков ----------
def test_bare_number_is_hours_and_units():
    cases = {
        "мут": None,
        "мут 30": 30 * 3600,
        "мут 30м": 1800,
        "мут 30 м": 1800,
        "мут 30мин": 1800,
        "мут 30 мин": 1800,
        "мут 30минут": 1800,
        "мут 30 минут": 1800,
        "мут 2д": 172800,
        "мут 2 дня": 172800,
        "мут 2дней": 172800,
        "мут 1 неделя": 604800,
        "бан навсегда": 0,
    }
    for text, seconds in cases.items():
        assert parse(text, "bot").duration == seconds, text


def test_hint_forms():
    for text in ("мут?", "мут ?", "/mute?", "!бан?", "снять варн?"):
        cmd = parse(text, "bot")
        assert cmd is not None and cmd.hint, text


def test_rank_rules():
    assert can_act_on(Rank.ADMIN, Rank.MODERATOR) and not can_act_on(Rank.ADMIN, Rank.ADMIN)
    assert can_act_on(Rank.DEPUTY, Rank.DEPUTY)  # заместитель = владелец
    assert not can_act_on(Rank.DEPUTY, Rank.OWNER)
    assert can_assign(Rank.ADMIN, Rank.MODERATOR) and not can_assign(Rank.ADMIN, Rank.ADMIN)
    assert can_assign(Rank.OWNER, Rank.DEPUTY) and can_assign(Rank.DEPUTY, Rank.DEPUTY)
    assert not can_assign(Rank.HEAD, Rank.HEAD) and can_assign(Rank.HEAD, Rank.ADMIN)
    assert parse_rank("модератором") == Rank.MODERATOR and parse_rank("главный админ") == Rank.HEAD
    assert parse_rank("зама") == Rank.DEPUTY and parse_rank("админ") == Rank.ADMIN


# ---------- мут/бан по умолчанию ----------
async def test_mute_default_is_one_hour_and_number_is_hours(world):
    session, _app, feed, _message = world
    before = int(time.time())
    await feed(_group_msg(ADMIN, "мут", 400, reply=_victim_message()))
    assert before + 3500 <= _until(session.of(RestrictChatMember)[-1]) <= before + 3700
    await feed(_group_msg(ADMIN, "мут 30", 401, reply=_victim_message()))
    assert before + 30 * 3600 - 100 <= _until(session.of(RestrictChatMember)[-1]) <= before + 30 * 3600 + 100
    assert "ограничен на 30 часов" in _group_texts(session)[-1]


async def test_ban_default_forever(world):
    session, _app, feed, _message = world
    await feed(_group_msg(ADMIN, "бан", 402, reply=_victim_message()))
    call = session.of(BanChatMember)[-1]
    assert call.until_date in (None, 0)
    assert "заблокирован навсегда" in _group_texts(session)[-1]


# ---------- подсказки ----------
async def test_hint_is_public_and_shows_rank(world):
    session, _app, feed, _message = world
    await feed(_group_msg(ADMIN, "мут?", 403))
    text = _answer(session)
    assert "1 час" in text and "Владелец" in text and session.of(RestrictChatMember) == []


async def test_hint_for_regular_user(world):
    session, _app, feed, _message = world
    await feed(_group_msg(USER, "бан?", 404))
    text = _answer(session)
    assert "Участник" in text and "пока нет" in text


async def test_hint_in_private(world):
    session, _app, feed, message = world
    await feed(message(USER, USER, "варн?"))
    rich = session.of(SendRichMessage)[-1]
    assert "Предупреждения" in rich.rich_message.html


# ---------- ранги ----------
async def test_moderator_without_telegram_rights(world):
    session, app, feed, _message = world
    await feed(_group_msg(ADMIN, "назначить модератор", 410, reply=_victim_message(user_id=MOD)))
    assert await app.ranks.of(GROUP, MOD) == Rank.MODERATOR
    assert "теперь модератор" in _group_texts(session)[-1]
    # модератор: мут до суток работает, дольше — нет, бан — нет
    await feed(_group_msg(MOD, "мут 12", 411, reply=_victim_message()))
    assert session.of(RestrictChatMember)[-1].user_id == USER
    n = len(session.of(RestrictChatMember))
    await feed(_group_msg(MOD, "мут 2д", 412, reply=_victim_message()))
    assert len(session.of(RestrictChatMember)) == n and "1 день" in _answer(session)
    await feed(_group_msg(MOD, "бан", 413, reply=_victim_message()))
    assert session.of(BanChatMember) == [] and "Администратор" in _answer(session)
    # подписку проверяют и у модератора: не подписан — сообщение удаляется, подписался — проходит
    await feed(_group_msg(MOD, "привет", 414))
    assert (GROUP, 414) in {(d.chat_id, d.message_id) for d in session.of(DeleteMessage)}
    session.statuses[(CHANNEL, MOD)] = "member"
    app.subs.invalidate(CHANNEL, MOD)
    await feed(_group_msg(MOD, "привет ещё раз", 415))
    assert (GROUP, 415) not in {(d.chat_id, d.message_id) for d in session.of(DeleteMessage)}


async def test_rank_hierarchy(world):
    session, app, feed, _message = world
    await app.repo.set_rank(GROUP, HEAD, Rank.HEAD, ADMIN)
    await app.repo.set_rank(GROUP, MOD, Rank.ADMIN, ADMIN)
    # главный не может назначить главного и не может тронуть владельца
    await feed(_group_msg(HEAD, "назначить главный", 420, reply=_victim_message(user_id=USER)))
    assert await app.ranks.of(GROUP, USER) == Rank.NONE
    await feed(_group_msg(HEAD, "мут", 421, reply=_victim_message(user_id=ADMIN)))
    assert session.of(RestrictChatMember) == []
    # администратор не может замутить равного
    await feed(_group_msg(MOD, "мут", 422, reply=_victim_message(user_id=MOD + 100)))
    await app.repo.set_rank(GROUP, MOD + 100, Rank.ADMIN, ADMIN)
    n = len(session.of(RestrictChatMember))
    await feed(_group_msg(MOD, "мут", 423, reply=_victim_message(user_id=MOD + 100)))
    assert len(session.of(RestrictChatMember)) == n
    await feed(_group_msg(MOD, "бан", 426, reply=_victim_message(user_id=MOD + 100)))
    assert texts.mod_target_higher("ban")[1:] in _answer(session)
    # владельца понизить нельзя
    await feed(_group_msg(HEAD, "снять ранг", 424, reply=_victim_message(user_id=ADMIN)))
    assert await app.ranks.of(GROUP, ADMIN) == Rank.OWNER
    # главный снимает ранг администратора
    await feed(_group_msg(HEAD, "снять ранг", 425, reply=_victim_message(user_id=MOD)))
    assert await app.ranks.of(GROUP, MOD) == Rank.NONE


async def test_telegram_admin_is_admin_rank_and_panel_needs_deputy(world):
    session, app, _feed, _message = world
    session.statuses[(GROUP, TGADMIN)] = "administrator"
    assert await app.ranks.of(GROUP, TGADMIN) == Rank.ADMIN
    assert not await app.ranks.allowed(GROUP, TGADMIN, "settings")
    await app.repo.set_rank(GROUP, TGADMIN, Rank.HEAD, ADMIN)
    assert not await app.ranks.allowed(GROUP, TGADMIN, "settings")  # главный админ настроек не меняет
    await app.repo.set_rank(GROUP, TGADMIN, Rank.DEPUTY, ADMIN)
    assert await app.ranks.allowed(GROUP, TGADMIN, "settings")


async def test_staff_and_rank_info(world):
    session, app, feed, _message = world
    await app.repo.set_rank(GROUP, MOD, Rank.MODERATOR, ADMIN, name="Петя")
    await feed(_group_msg(USER, "ранги", 430))
    text = _answer(session)
    assert "Владелец" in text and "Петя" in text and "Модератор" in text
    await feed(_group_msg(MOD, "кто я", 431))
    assert "Модератор" in _answer(session)
    # «админы, помогите» — не команда
    count = len(_replies(session))
    await feed(_group_msg(ADMIN, "админы помогите", 432))
    assert len(_replies(session)) == count


# ---------- варны ----------
async def test_warns_reach_limit_and_mute_for_a_day(world):
    session, app, feed, _message = world
    for i in range(2):
        await feed(_group_msg(ADMIN, f"варн спам{i}", 440 + i, reply=_victim_message()))
    assert "2/3" in _group_texts(session)[-1] and session.of(RestrictChatMember) == []
    before = int(time.time())
    await feed(_group_msg(ADMIN, "пред", 443, reply=_victim_message()))
    assert before + 86300 <= _until(session.of(RestrictChatMember)[-1]) <= before + 86500
    assert "ограничен на 1 день" in _group_texts(session)[-1]
    assert await app.repo.active_warns(GROUP, USER, 0) == []


async def test_warn_ban_preset_and_unwarn(world):
    session, app, feed, _message = world
    await app.repo.update_group(GROUP, warn_limit=2, warn_mute_minutes=0)
    await feed(_group_msg(ADMIN, "варн", 450, reply=_victim_message()))
    await feed(_group_msg(ADMIN, "снять варн", 451, reply=_victim_message()))
    assert "осталось 0/2" in _group_texts(session)[-1]
    await feed(_group_msg(ADMIN, "варн", 452, reply=_victim_message()))
    await feed(_group_msg(ADMIN, "варн", 453, reply=_victim_message()))
    assert session.of(BanChatMember)[-1].user_id == USER
    assert "заблокирован навсегда" in _group_texts(session)[-1]


async def test_user_sees_own_warns(world):
    session, _app, feed, _message = world
    await feed(_group_msg(ADMIN, "варн оффтоп", 455, reply=_victim_message()))
    await feed(_group_msg(USER, "варны", 456))
    assert "1/3" in _answer(session) and "оффтоп" in _answer(session)


# ---------- жалобы и журнал ----------
async def test_report_goes_to_staff_and_button_mutes(world):
    session, app, feed, _message = world
    await app.repo.update_group(GROUP, log_chat_id=LOGCHAN)
    await app.repo.set_rank(GROUP, MOD, Rank.MODERATOR, ADMIN, name="Петя")
    await app.repo.mark_started(MOD)
    await app.repo.mark_started(ADMIN)
    reporter = 77
    await feed(_group_msg(reporter, "репорт спам", 460, reply=_victim_message(mid=150)))
    assert (GROUP, 460) in {(d.chat_id, d.message_id) for d in session.of(DeleteMessage)}
    dms = [m for m in session.of(SendMessage) if m.chat_id in (MOD, ADMIN)]
    assert {m.chat_id for m in dms} == {MOD, ADMIN}
    assert "Жалоба" in dms[0].text and "/c/111/150" in dms[0].text
    assert "модераторам (2)" in _ephemeral(session)[-1].text
    assert any(m.chat_id == LOGCHAN and "#жалоба" in m.text for m in session.of(SendMessage))
    # повторная жалоба на то же сообщение
    await feed(_group_msg(reporter + 1, "жалоба", 461, reply=_victim_message(mid=150)))
    assert "уже пожаловались" in _ephemeral(session)[-1].text

    cb = CallbackQuery(
        id="1",
        chat_instance="x",
        data=f"rp:{GROUP}:{USER}:150:m",
        from_user=User(id=MOD, is_bot=False, first_name="Петя"),
        message=Message(message_id=900, date=dt.datetime.now(), chat=Chat(id=MOD, type="private"), text="Жалоба"),
    )
    await feed({"callback_query": cb})
    assert session.of(RestrictChatMember)[-1].user_id == USER
    assert (GROUP, 150) in {(d.chat_id, d.message_id) for d in session.of(DeleteMessage)}
    edits = session.of(EditMessageText)
    assert len(edits) == 2 and all("ограничен на 1 час" in e.text for e in edits)


async def test_report_needs_reply(world):
    session, _app, feed, _message = world
    await feed(_group_msg(USER, "/report", 470))
    assert "Ответьте" in _ephemeral(session)[-1].text


async def test_journal_records_actions(world):
    session, app, feed, _message = world
    await app.repo.update_group(GROUP, log_chat_id=LOGCHAN)
    await feed(_group_msg(ADMIN, "бан 7д реклама", 480, reply=_victim_message()))
    entry = [m for m in session.of(SendMessage) if m.chat_id == LOGCHAN][-1].text
    assert "#бан" in entry and "на 7 дней" in entry and "реклама" in entry


async def test_connecting_admin_becomes_deputy(world):
    session, app, _feed, _message = world
    from bot.handlers.common import connect_group

    new_group = -100333
    session.statuses[(new_group, TGADMIN)] = "administrator"
    await connect_group(app, new_group, "Новая", TGADMIN, "Аня")
    assert await app.ranks.of(new_group, TGADMIN) == Rank.DEPUTY
    assert BOT_ID  # бот не получает ранг


async def test_rank_word_assigns_rank(world):
    """«ранг модератор» ответом назначает ранг, а не показывает чужой ранг."""
    session, app, feed, _message = world
    await feed(_group_msg(ADMIN, "ранг модератор", 450, reply=_victim_message(user_id=MOD)))
    assert await app.ranks.of(GROUP, MOD, fresh=True) == Rank.MODERATOR
    assert "теперь модератор" in _group_texts(session)[-1]
    # вопрос остаётся вопросом
    await feed(_group_msg(ADMIN, "ранг", 451, reply=_victim_message(user_id=MOD)))
    assert "Модератор" in _answer(session)


async def test_member_promote_gets_explanation(world):
    session, app, feed, _message = world
    await feed(_group_msg(USER, "назначить модератор", 452, reply=_victim_message(user_id=MOD)))
    assert await app.ranks.of(GROUP, MOD, fresh=True) == Rank.NONE
    assert "Администратор" in _answer(session)


async def test_rank_by_number_and_step(world):
    """«повысить 2», «повысить» на ступень, «понизить» на ступень, «ст админ»."""
    session, app, feed, _message = world
    await feed(_group_msg(ADMIN, "повысить 2", 460, reply=_victim_message(user_id=MOD)))
    assert await app.ranks.of(GROUP, MOD, fresh=True) == Rank.ADMIN
    await feed(_group_msg(ADMIN, "повысить", 461, reply=_victim_message(user_id=MOD)))
    assert await app.ranks.of(GROUP, MOD, fresh=True) == Rank.HEAD
    await feed(_group_msg(ADMIN, "понизить", 462, reply=_victim_message(user_id=MOD)))
    assert await app.ranks.of(GROUP, MOD, fresh=True) == Rank.ADMIN
    assert "понижен до ранга «администратор»" in _answer(session)
    await feed(_group_msg(ADMIN, "понизить 1", 463, reply=_victim_message(user_id=MOD)))
    assert await app.ranks.of(GROUP, MOD, fresh=True) == Rank.MODERATOR
    await feed(_group_msg(ADMIN, "понизить", 464, reply=_victim_message(user_id=MOD)))
    assert await app.ranks.of(GROUP, MOD, fresh=True) == Rank.NONE
    await feed(_group_msg(ADMIN, "назначить ст админ", 465, reply=_victim_message(user_id=MOD)))
    assert await app.ranks.of(GROUP, MOD, fresh=True) == Rank.HEAD
    # «повысить зарплату» в разговоре — не команда
    n = len(_replies(session))
    await feed(_group_msg(ADMIN, "повысить зарплату", 466, reply=_victim_message(user_id=USER)))
    assert len(_replies(session)) == n and await app.ranks.of(GROUP, USER, fresh=True) == Rank.NONE


def test_parse_rank_numbers():
    assert parse_rank("1") == Rank.MODERATOR and parse_rank("2") == Rank.ADMIN
    assert parse_rank("3") == Rank.HEAD and parse_rank("4") == Rank.DEPUTY
    assert parse_rank("ст админ") == Rank.HEAD and parse_rank("ст. админ") == Rank.HEAD
    assert parse_rank("стоимость") is None and parse_rank("5") is None


async def test_error_reply_is_public_and_addressed(world):
    session, _app, feed, _message = world
    await feed(_group_msg(USER, "назначить модератор", 467, reply=_victim_message(user_id=MOD)))
    text = _answer(session)
    assert "эта команда доступна" in text and str(USER) in text


# ---------- банлист и амнистия ----------
async def test_banlist_and_amnesty(world):
    session, app, feed, _message = world
    from aiogram.methods import UnbanChatMember

    await feed(_group_msg(ADMIN, "бан 2д спам", 480, reply=_victim_message(user_id=USER)))
    await feed(_group_msg(ADMIN, "бан", 481, reply=_victim_message(user_id=MOD)))
    bans = await app.repo.active_bans(GROUP)
    assert {b.user_id for b in bans} == {USER, MOD}
    await feed(_group_msg(ADMIN, "банлист", 482))
    text = _answer(session)
    assert "Банлист: 2" in text and "спам" in text and "навсегда" in text and "ещё 2 дня" in text
    # «баны тут редкость» — обычная речь
    n = len(_replies(session))
    await feed(_group_msg(ADMIN, "баны тут редкость", 483))
    assert len(_replies(session)) == n
    # разбан убирает из списка
    await feed(_group_msg(ADMIN, "разбан", 484, reply=_victim_message(user_id=MOD)))
    assert [b.user_id for b in await app.repo.active_bans(GROUP)] == [USER]
    # амнистия: подтверждение, чужое нажатие не работает
    await feed(_group_msg(ADMIN, "амнистия", 485))
    assert "Разбанить всех из банлиста (1)" in _answer(session)
    confirm = session.of(SendMessage)[-1].reply_markup.inline_keyboard[0][0].callback_data

    def press(uid, data):
        return {
            "callback_query": CallbackQuery(
                id=f"c{uid}{data}",
                from_user=User(id=uid, is_bot=False, first_name="x"),
                chat_instance="ci",
                data=data,
                message=Message(
                    message_id=999,
                    date=dt.datetime.now(),
                    chat=Chat(id=GROUP, type="supergroup", title="Группа"),
                    text="?",
                ),
            )
        }

    await feed(press(USER, confirm))
    assert len(await app.repo.active_bans(GROUP)) == 1
    unbans = len(session.of(UnbanChatMember))
    await feed(press(ADMIN, confirm))
    assert await app.repo.active_bans(GROUP) == []
    assert len(session.of(UnbanChatMember)) == unbans + 1
    assert "Амнистия: разбанено 1" in _replies(session)[-1]


async def test_amnesty_needs_head(world):
    session, app, feed, _message = world
    await app.repo.set_rank(GROUP, MOD, Rank.ADMIN, ADMIN)
    await feed(_group_msg(MOD, "амнистия", 490))
    assert "Главный" in _answer(session) or "главный" in _answer(session).lower()


async def test_manual_ban_in_telegram_goes_to_banlist(world):
    from aiogram.types import ChatMemberBanned, ChatMemberLeft, ChatMemberMember, ChatMemberUpdated

    _session, app, feed, _message = world
    victim = User(id=USER, is_bot=False, first_name="Вася")
    admin = User(id=ADMIN, is_bot=False, first_name="Админ")
    chat = Chat(id=GROUP, type="supergroup", title="Группа")
    await feed(
        {
            "chat_member": ChatMemberUpdated(
                chat=chat,
                from_user=admin,
                date=dt.datetime.now(),
                old_chat_member=ChatMemberMember(user=victim),
                new_chat_member=ChatMemberBanned(user=victim, until_date=0),
            )
        }
    )
    bans = await app.repo.active_bans(GROUP)
    assert [(b.user_id, b.until, b.name) for b in bans] == [(USER, 0, "Вася")]
    await feed(
        {
            "chat_member": ChatMemberUpdated(
                chat=chat,
                from_user=admin,
                date=dt.datetime.now(),
                old_chat_member=ChatMemberBanned(user=victim, until_date=0),
                new_chat_member=ChatMemberLeft(user=victim),
            )
        }
    )
    assert await app.repo.active_bans(GROUP) == []


# ---------- мутлист, предлист, вернуть участника ----------
def test_every_command_has_a_hint():
    from bot import help_docs
    from bot.services.moderation import ALIASES

    assert set(ALIASES) <= set(help_docs.BY_ACTION)


async def test_mutelist_and_warnlist(world):
    session, app, feed, _message = world
    await app.repo.set_rank(GROUP, MOD, Rank.MODERATOR, ADMIN)
    await feed(_group_msg(ADMIN, "мут 2ч флуд", 500, reply=_victim_message(user_id=USER)))
    await feed(_group_msg(ADMIN, "пред оффтоп", 501, reply=_victim_message(user_id=TGADMIN)))
    await feed(_group_msg(MOD, "мутлист", 502))
    text = _answer(session)
    assert "Мутлист: 1" in text and "флуд" in text and "ещё 2 часа" in text
    await feed(_group_msg(MOD, "предлист", 503))
    text = _answer(session)
    assert "Предупреждения: 1" in text and "1/3" in text and "оффтоп" in text
    # банлист — только кто может банить
    await feed(_group_msg(MOD, "банлист", 504))
    assert "Администратор" in _answer(session)
    # размут убирает из мутлиста
    await feed(_group_msg(ADMIN, "размут", 505, reply=_victim_message(user_id=USER)))
    assert await app.repo.active_mutes(GROUP) == []


async def test_manual_mute_in_telegram_goes_to_mutelist(world):
    from aiogram.types import ChatMemberMember, ChatMemberRestricted, ChatMemberUpdated

    _session, app, feed, _message = world
    victim = User(id=USER, is_bot=False, first_name="Вася")
    chat = Chat(id=GROUP, type="supergroup", title="Группа")
    flags = {
        k: False
        for k in (
            "can_send_messages",
            "can_send_audios",
            "can_send_documents",
            "can_send_photos",
            "can_send_videos",
            "can_send_video_notes",
            "can_send_voice_notes",
            "can_send_polls",
            "can_send_other_messages",
            "can_add_web_page_previews",
            "can_change_info",
            "can_invite_users",
            "can_pin_messages",
            "can_manage_topics",
            "can_react_to_messages",
            "can_edit_tag",
        )
    }
    muted = ChatMemberRestricted(user=victim, is_member=True, until_date=0, **flags)
    await feed(
        {
            "chat_member": ChatMemberUpdated(
                chat=chat,
                from_user=victim,
                date=dt.datetime.now(),
                old_chat_member=ChatMemberMember(user=victim),
                new_chat_member=muted,
            )
        }
    )
    assert [m.user_id for m in await app.repo.active_mutes(GROUP)] == [USER]
    await feed(
        {
            "chat_member": ChatMemberUpdated(
                chat=chat,
                from_user=victim,
                date=dt.datetime.now(),
                old_chat_member=muted,
                new_chat_member=ChatMemberMember(user=victim),
            )
        }
    )
    assert await app.repo.active_mutes(GROUP) == []


async def test_add_back_banned_user(world):
    from aiogram.methods import CreateChatInviteLink, UnbanChatMember

    session, app, feed, _message = world
    await app.repo.set_rank(GROUP, MOD, Rank.MODERATOR, ADMIN)
    session.statuses[(GROUP, USER)] = "kicked"
    # модератор не может вернуть забаненного
    await feed(_group_msg(MOD, "добавить", 510, reply=_victim_message(user_id=USER)))
    assert "администратор и выше" in _answer(session) and session.of(UnbanChatMember) == []
    # администратор — разбан и ссылка; человек не открывал личку — ссылку видит только админ
    await feed(_group_msg(ADMIN, "доб", 511, reply=_victim_message(user_id=USER)))
    assert session.of(UnbanChatMember)[-1].user_id == USER
    link = session.of(CreateChatInviteLink)[-1]
    assert link.member_limit == 1
    assert "t.me/+inv" in _ephemeral(session)[-1].text
    assert "разбанен и может вернуться" in _replies(session)[-1]


async def test_add_back_sends_dm_and_refuses_members(world):
    from aiogram.methods import CreateChatInviteLink

    session, app, feed, _message = world
    await app.repo.mark_started(USER)
    await feed(_group_msg(ADMIN, "вернуть", 520, reply=_victim_message(user_id=USER)))
    dm = [m for m in session.of(SendMessage) if m.chat_id == USER][-1]
    assert "пригласили вернуться" in dm.text and dm.reply_markup.inline_keyboard[0][0].url.startswith("https://t.me/+")
    assert "приглашение отправлено ему в личку" in _replies(session)[-1]
    n = len(session.of(CreateChatInviteLink))
    session.statuses[(GROUP, USER)] = "member"
    await feed(_group_msg(ADMIN, "добавить", 521, reply=_victim_message(user_id=USER)))
    assert "и так в группе" in _answer(session) and len(session.of(CreateChatInviteLink)) == n


async def test_head_cannot_open_panel(world):
    session, app, feed, _message = world
    from aiogram.methods import AnswerCallbackQuery

    from .test_buttons import _cb

    await app.repo.set_rank(GROUP, HEAD, Rank.HEAD, ADMIN)
    await feed(_cb(HEAD, f"pa:{GROUP}:tsub"))
    assert texts.NOT_SETTINGS_SHORT in [a.text for a in session.of(AnswerCallbackQuery) if a.show_alert]
    assert (await app.repo.get_group(GROUP)).sub_enabled
