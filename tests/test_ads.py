"""Чистка рекламы: удаляются только сообщения ботов с признаками рекламы."""

from __future__ import annotations

import datetime as dt

from aiogram.methods import DeleteMessage
from aiogram.types import Chat, InlineKeyboardButton, InlineKeyboardMarkup, Message, MessageEntity, User

from bot.services.ads import detect

from . import test_e2e
from .test_e2e import ADMIN, CHANNEL, GROUP, USER

world = test_e2e.world

AD_BOT = User(id=5550001, is_bot=True, first_name="GameBot", username="game_bot")
URL_KB = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Играть", url="https://t.me/x")]])


def _msg(text: str = "", *, sender: User = AD_BOT, mid: int = 400, via: User | None = None, markup=None,
         entities=None) -> Message:
    return Message(
        message_id=mid, date=dt.datetime.now(), chat=Chat(id=GROUP, type="supergroup", title="Группа"),
        from_user=sender, text=text, via_bot=via, reply_markup=markup, entities=entities,
    )


def _deleted(session) -> set[int]:
    return {d.message_id for d in session.of(DeleteMessage) if d.chat_id == GROUP}


# ---------- распознавание ----------
SUB_KB = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Подписаться", url="https://t.me/promo")]])


def test_detect_signals():
    assert detect(_msg("Лучшие сигналы!", markup=SUB_KB)).reason == "кнопка-ссылка и рекламные слова"
    assert detect(_msg("Заходи в наш канал t.me/somechannel")).reason == "ссылка и рекламные слова"
    assert detect(_msg("скидка 50% https://example.com")).reason == "ссылка и рекламные слова"
    assert detect(_msg("бонус тут", entities=[MessageEntity(type="text_link", offset=6, length=3, url="https://a.b")]))
    assert detect(_msg("Подпишись на @best_channel")).reason == "упоминание и рекламные слова"
    assert detect(_msg("Казино! Бонус и промокод каждый день")).reason == "рекламные слова"


def test_detect_ignores_ordinary_bot_messages():
    assert detect(_msg("Ход игрока @vasya: е2-е4")) is None
    assert detect(_msg("Реакция на сообщение засчитана")) is None
    assert detect(_msg("Добро пожаловать в группу!")) is None
    # Обычные боты со ссылкой или кнопкой — не реклама.
    assert detect(_msg("Нажми, чтобы играть!", markup=URL_KB)) is None
    assert detect(_msg("https://youtu.be/dQw4w9WgXcQ")) is None
    assert detect(_msg("Правила группы: https://telegra.ph/rules")) is None
    assert detect(_msg("Промокод на скидку 50%!")) is None  # некуда звать — не реклама


async def test_anonymous_admin_and_channel_posts_are_not_bot_messages(world):
    session, app, feed, message = world
    anon = User(id=1087968824, is_bot=True, first_name="Group", username="GroupAnonymousBot")
    msg = Message(message_id=410, date=dt.datetime.now(), chat=Chat(id=GROUP, type="supergroup", title="Группа"),
                  from_user=anon, sender_chat=Chat(id=GROUP, type="supergroup", title="Группа"),
                  text="Подпишитесь на наш канал t.me/news — скидки!")
    await feed({"message": msg})
    assert 410 not in _deleted(session)


# ---------- в группе ----------
async def test_bot_ad_is_deleted(world):
    session, app, feed, message = world
    await feed({"message": _msg("Лучший канал: t.me/promo", mid=401)})
    await feed({"message": _msg("Обновление готово", markup=URL_KB, mid=409)})
    assert 409 not in _deleted(session)
    assert 401 in _deleted(session)
    assert await app.repo.count_punishments(GROUP, "ad") == 1


async def test_ordinary_bot_message_stays(world):
    session, app, feed, message = world
    await feed({"message": _msg("Раунд окончен, победил Вася", mid=402)})
    assert 402 not in _deleted(session)


async def test_human_messages_are_never_checked_for_ads(world):
    session, app, feed, message = world
    human = User(id=ADMIN, is_bot=False, first_name="Админ")
    await feed({"message": _msg("Подпишись на канал t.me/promo, скидка!", sender=human, mid=403)})
    assert 403 not in _deleted(session)


async def test_message_via_inline_bot_is_checked(world):
    session, app, feed, message = world
    human = User(id=USER, is_bot=False, first_name="Вася")
    session.statuses[(CHANNEL, USER)] = "member"  # подписан: обычная проверка пропускает
    await feed({"message": _msg("Заходи, бонус каждому", sender=human, via=AD_BOT, markup=URL_KB, mid=404)})
    assert 404 in _deleted(session)


async def test_switch_off_in_panel(world):
    session, app, feed, message = world
    await app.repo.update_group(GROUP, ads_enabled=False)
    await feed({"message": _msg("Подпишись t.me/promo", mid=405)})
    assert 405 not in _deleted(session)


async def test_trusted_and_admin_bots_are_exempt(world):
    session, app, feed, message = world
    await app.repo.add_trusted(GROUP, AD_BOT.id, ADMIN)
    await feed({"message": _msg("Подпишись t.me/promo", mid=406)})
    admin_bot = User(id=5550002, is_bot=True, first_name="Helper")
    session.statuses[(GROUP, admin_bot.id)] = "creator"
    await feed({"message": _msg("Скидка! https://example.com", sender=admin_bot, mid=407)})
    assert not ({406, 407} & _deleted(session))


async def test_ad_added_by_edit_is_deleted(world):
    session, app, feed, message = world
    await feed({"edited_message": _msg("Купи со скидкой по промокоду t.me/shop", mid=408)})
    assert 408 in _deleted(session)


async def test_panel_toggle(world):
    session, app, feed, message = world
    from .test_buttons import _cb

    await feed(_cb(ADMIN, f"pa:{GROUP}:tads"))
    assert not (await app.repo.get_group(GROUP)).ads_enabled
    await feed(_cb(USER, f"pa:{GROUP}:tads"))  # не админ — без изменений
    assert not (await app.repo.get_group(GROUP)).ads_enabled
