"""Антиреклама: границы проверки, ссылки, совместимость старых кнопок."""

from __future__ import annotations

import datetime as dt

from aiogram.methods import AnswerCallbackQuery, DeleteMessage, EditMessageText, SendMessage
from aiogram.types import Chat, InlineKeyboardButton, InlineKeyboardMarkup, Message, MessageEntity, User

from bot import texts
from bot.services import ads
from bot.services.tglinks import LinkInspector, parse_page

from . import test_e2e
from .test_e2e import ADMIN, CHANNEL, GROUP, USER

world = test_e2e.world

AD_BOT = User(id=5550001, is_bot=True, first_name="GameBot", username="game_bot")
GROUP2, GROUP3, LOG = -100333, -100444, -100555


def _kb(text: str, url: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=text, url=url)]])


def _msg(
    text: str = "",
    *,
    sender: User = AD_BOT,
    mid: int = 400,
    via: User | None = None,
    markup=None,
    entities=None,
    chat: int = GROUP,
    reply_to: Message | None = None,
) -> Message:
    return Message(
        message_id=mid,
        date=dt.datetime.now(),
        chat=Chat(id=chat, type="supergroup", title="Группа"),
        from_user=sender,
        text=text,
        via_bot=via,
        reply_markup=markup,
        entities=entities,
        reply_to_message=reply_to,
    )


def _human(text: str, uid: int = USER, chat: int = GROUP, mid: int = 300) -> Message:
    return _msg(text, sender=User(id=uid, is_bot=False, first_name="Вася"), chat=chat, mid=mid)


def _deleted(session, chat: int = GROUP) -> set[int]:
    return {d.message_id for d in session.of(DeleteMessage) if d.chat_id == chat}


# ---------- разбор ----------
def test_links_own_and_foreign():
    own = {"game_bot", "mygroup"}
    m = _msg(
        "Играть: t.me/game_bot?start=1, чат @mygroup, канал t.me/news_ru/15, вход t.me/+AbCdEf123456, "
        "сайт https://youtube.com/watch?v=1",
        markup=_kb("Друзья", "https://t.me/joinchat/XyZ987654"),
    )
    links = ads.extract_links(m, own)
    assert links.telegram == ["news_ru", "+AbCdEf123456", "+XyZ987654"]
    assert links.sites == ["youtube.com"]
    hidden = _msg("тут", entities=[MessageEntity(type="text_link", offset=0, length=3, url="https://t.me/casino777")])
    assert ads.extract_links(hidden, set()).telegram == ["casino777"]


def test_markers_and_words():
    assert ads.has_marker("Лучшие курсы\nРеклама. ООО Ромашка, erid: 2VtzqxABC")
    assert ads.has_marker("#реклама Новый сервис")
    assert ads.has_marker("Реклама\nКупите слона")
    assert not ads.has_marker("Реклама удалена ботом")
    assert ads.ad_words("Казино 777 — подпишись!")[:2] == ["казино", "подпишись"]
    assert ads.ad_words("Реакция засчитана") == []


def test_parse_tme_pages():
    bot = parse_page(
        "BotFather",
        '<meta property="og:title" content="BotFather">'
        '<meta property="og:description" content="Create bots">'
        '<a class="tgme_action_button_new shine" href="x">Start Bot</a>',
    )
    assert bot.kind == "bot" and bot.title == "BotFather"
    chan = parse_page(
        "casino",
        '<meta property="og:title" content="Казино &amp; слоты">'
        '<meta property="og:description" content="Бонус каждый день">'
        '<div class="tgme_page_extra">12 345 subscribers</div>',
    )
    assert (chan.kind, chan.title) == ("channel", "Казино & слоты")
    grp = parse_page("chat", '<meta property="og:title" content="Чат"><div class="tgme_page_extra">388 members</div>')
    assert grp.kind == "group"
    none = parse_page(
        "zz", '<meta property="og:title" content="Telegram: Contact @zz"><meta property="og:description" content="">'
    )
    assert none.kind == "unknown"


# ---------- в группе ----------
async def test_two_ad_words_delete_at_once(world):
    session, app, feed, _message = world
    await feed({"message": _msg("Лучшее казино — подпишись и забирай t.me/lucky", mid=401)})
    assert 401 in _deleted(session)
    assert await app.repo.count_punishments(GROUP, "ad") == 0


async def test_marker_deletes(world):
    session, _app, feed, _message = world
    await feed({"message": _msg("Курсы Python\nРеклама. erid: 2VtzqxABC", mid=402)})
    assert 402 in _deleted(session)


async def test_ordinary_bots_stay(world):
    session, _app, feed, _message = world
    await feed({"message": _msg("Раунд окончен, победил Вася", mid=403)})
    await feed(
        {"message": _msg("Нажми, чтобы играть!", markup=_kb("Играть", "https://t.me/game_bot?start=g1"), mid=404)}
    )
    await feed({"message": _msg("https://youtu.be/dQw4w9WgXcQ", mid=405)})
    assert not {403, 404, 405} & _deleted(session)


async def test_unprompted_link_to_foreign_channel_stays(world):
    session, _app, feed, _message = world
    await feed({"message": _msg("Новинки тут", markup=_kb("Открыть", "https://t.me/other_channel"), mid=406)})
    assert 406 not in _deleted(session)


async def test_reply_to_request_with_foreign_link_stays(world):
    session, _app, feed, _message = world
    ask = _human("/news@game_bot")
    await feed({"message": ask})
    await feed({"message": _msg("Источник: t.me/news_ru", mid=407)})  # ответ на команду
    await feed({"message": _msg("Вот: t.me/news_ru/5", mid=408, reply_to=_human("покажи новости"))})
    assert not {407, 408} & _deleted(session)


async def test_link_page_never_requested(world, monkeypatch):
    from unittest.mock import AsyncMock

    session, _app, feed, _message = world
    inspect = AsyncMock()
    monkeypatch.setattr(LinkInspector, "inspect", inspect)
    await feed(
        {
            "message": _msg(
                "Держи", mid=409, reply_to=_human("скинь что-нибудь"), markup=_kb("Открыть", "https://t.me/lucky_win")
            )
        }
    )
    assert 409 not in _deleted(session)
    inspect.assert_not_called()


async def test_does_not_learn_links_across_groups(world):
    session, app, feed, _message = world
    for g in (GROUP2, GROUP3):
        await app.repo.register_group(g, f"g{g}")
    # Повтор ссылки не влияет на решение.
    await feed({"message": _msg("Заходите: t.me/spam_hub", mid=410)})
    await feed({"message": _msg("Заходите: t.me/spam_hub", mid=411, chat=GROUP2)})
    assert 410 not in _deleted(session) and 411 not in _deleted(session, GROUP2)

    await feed({"message": _msg("Вот: @spam_hub", mid=412, chat=GROUP3, reply_to=_human("?", chat=GROUP3))})
    assert 412 not in _deleted(session, GROUP3)


async def test_not_an_ad_button(world):
    session, app, feed, _message = world
    from .test_buttons import _cb

    await app.repo.update_group(GROUP, log_chat_id=LOG)
    await feed({"message": _msg("Заходите: t.me/my_friends_chat", mid=413)})
    await feed({"message": _msg("Вот: https://shop.example", mid=416)})
    assert "подозрительно" in session.of(SendMessage)[-1].text
    assert not _deleted(session)
    await app.repo.note_member(GROUP, 88888, "Offer", "my_friends_chat", is_bot=True)
    await feed({"message": _msg("Казино, подпишись t.me/my_friends_chat", mid=417)})
    assert _deleted(session) == {417}
    assert all(m.chat_id == LOG for m in session.of(SendMessage))
    button = session.of(SendMessage)[-1].reply_markup.inline_keyboard[0][0]
    assert button.callback_data == f"na:{GROUP}:{AD_BOT.id}"

    await feed(_cb(USER, button.callback_data, chat_id=LOG, chat_type="channel"))
    assert texts.NOT_AD_DENIED in [a.text for a in session.of(AnswerCallbackQuery) if a.show_alert]
    assert not await app.repo.is_trusted(GROUP, AD_BOT.id)

    await feed(_cb(ADMIN, button.callback_data, chat_id=LOG, chat_type="channel"))
    assert await app.repo.is_trusted(GROUP, AD_BOT.id)
    await feed({"message": _msg("Казино, подпишись t.me/my_friends_chat", mid=414)})
    assert 414 not in _deleted(session)


async def test_human_messages_are_never_checked(world):
    session, _app, feed, _message = world
    human = User(id=ADMIN, is_bot=False, first_name="Админ")
    await feed({"message": _msg("Подпишись на казино t.me/promo", sender=human, mid=415)})
    assert 415 not in _deleted(session)


async def test_anonymous_admin_and_channel_posts_are_not_bot_messages(world):
    session, _app, feed, _message = world
    anon = User(id=1087968824, is_bot=True, first_name="Group", username="GroupAnonymousBot")
    msg = Message(
        message_id=416,
        date=dt.datetime.now(),
        chat=Chat(id=GROUP, type="supergroup", title="Группа"),
        from_user=anon,
        sender_chat=Chat(id=GROUP, type="supergroup", title="Группа"),
        text="Подпишитесь на наш канал t.me/news — скидки!",
    )
    await feed({"message": msg})
    assert 416 not in _deleted(session)


async def test_message_via_inline_bot(world):
    session, _app, feed, _message = world
    human = User(id=USER, is_bot=False, first_name="Вася")
    session.statuses[(CHANNEL, USER)] = "member"  # подписан: обычная проверка пропускает
    # Человек сам выбрал inline-результат со ссылкой — не реклама.
    await feed({"message": _msg("Песня: t.me/music_channel/7", sender=human, via=AD_BOT, mid=417)})
    # Даже явная реклама через inline остаётся.
    await feed({"message": _msg("Казино! Забирай бонус за регистрацию", sender=human, via=AD_BOT, mid=418)})
    assert 417 not in _deleted(session) and 418 not in _deleted(session)


async def test_switch_off_in_panel(world):
    session, app, feed, _message = world
    await app.repo.update_group(GROUP, ads_enabled=False)
    await feed({"message": _msg("Казино, подпишись t.me/promo", mid=419)})
    assert 419 not in _deleted(session)


async def test_trusted_bots_exempt_admin_bots_not(world):
    session, app, feed, _message = world
    await app.repo.add_trusted(GROUP, AD_BOT.id, ADMIN)
    await feed({"message": _msg("Казино, подпишись t.me/promo", mid=420)})
    assert 420 not in _deleted(session)
    # Бот-администратор не доверенный автоматически — проверяется.
    admin_bot = User(id=5550002, is_bot=True, first_name="Helper")
    session.statuses[(GROUP, admin_bot.id)] = "administrator"
    await feed({"message": _msg("Купи со скидкой по промокоду! https://example.com", sender=admin_bot, mid=421)})
    assert 421 in _deleted(session)
    # Человек-админ через inline-бота — доверенный.
    human_admin = User(id=ADMIN, is_bot=False, first_name="Админ")
    await feed(
        {
            "message": _msg(
                "Казино! Бонус каждому",
                sender=human_admin,
                via=User(id=5550003, is_bot=True, first_name="Inline"),
                mid=423,
            )
        }
    )
    assert 423 not in _deleted(session)


async def test_ad_added_by_edit_is_deleted(world):
    session, _app, feed, _message = world
    await feed({"edited_message": _msg("Купи со скидкой по промокоду https://shop.example", mid=422)})
    assert 422 in _deleted(session)


async def test_panel_toggle(world):
    session, app, feed, _message = world
    from .test_buttons import _cb

    await feed(_cb(ADMIN, f"pa:{GROUP}:tads"))
    assert not (await app.repo.get_group(GROUP)).ads_enabled
    await feed(_cb(USER, f"pa:{GROUP}:tads"))  # не админ — без изменений
    assert not (await app.repo.get_group(GROUP)).ads_enabled
    assert session.of(EditMessageText)


# ---------- маскировка, слова в ссылках, пересылки ----------
def test_obfuscated_words():
    assert "казино" in ads.ad_words("кaзинo")  # латинские a и o
    assert "казино" in ads.ad_words("к@зин0")
    assert ads.ad_words("К а з и н о")[0].startswith("казино")
    assert ads.ad_words("kazino777") == ["kazino777"]
    assert ads.ad_words("я и ты, ok") == [] and ads.ad_words("Mario 3000") == []


async def test_spaced_and_mixed_words_delete(world):
    session, _app, feed, _message = world
    await feed({"message": _msg("Лучшее к а з и н о, бoнус каждому t.me/offer", mid=430)})
    assert 430 in _deleted(session)


async def test_ad_words_in_link_names(world):
    session, _app, feed, _message = world
    ask = _human("/top@game_bot")
    await feed({"message": ask})  # даже в ответ на просьбу
    await feed({"message": _msg("Держи @casino_bonus", mid=431)})
    assert 431 not in _deleted(session)
    await feed({"message": _msg("Вот: @free_music", mid=433, reply_to=_human("музыку бы"))})
    assert 433 not in _deleted(session)  # одно слово в имени ссылки — не реклама


async def test_forward_from_foreign_channel_stays(world):
    session, _app, feed, _message = world
    from aiogram.types import MessageOriginChannel

    origin = MessageOriginChannel(
        date=dt.datetime.now(),
        chat=Chat(id=-100999, type="channel", title="Чужой", username="foreign_news"),
        message_id=5,
    )
    msg = _msg("Смотрите, что нашли", mid=432).model_copy(update={"forward_origin": origin})
    await feed({"message": msg})
    assert 432 not in _deleted(session)


def test_unique_words_and_boundaries():
    assert ads.ad_words("Бонус100 за уровень") == ["бонус100"]
    assert ads.ad_words("Бонус100 БОНУС100 бoнус100") == ["бонус100"]
    assert ads.ad_words("earned freelancer freebie sales salesman акционер акциям слотик слотный") == []
    assert ads.ad_words("free earn sale слот акция") == ["free", "earn", "sale", "слот", "акция"]
    assert ads.ad_words("https://example.com/claim/free @casino_bonus") == []


async def test_two_categories_and_destination(world):
    session, app, feed, _ = world
    for mid, text in enumerate(
        (
            "Бонус100 за уровень",
            "@vasya, твой ход",
            "бесплатная доставка, скидка 10%",
            "бесплатная доставка, скидка 10% https://store.example",
            "Казино, подпишись",
            "Казино, подпишись @unknown_bot",
            "Подпишись, переходи на наш канал t.me/newsfeed",
            "Казино, подпишись tg://user?id=55555",
            "Казино, подпишись https://t.me/+79999999999",
            "Казино, подпишись t.me/game_bot",
            "Казино, подпишись: t.me/...",
            "Казино, подпишись: t.me/advertiser",
        ),
        500,
    ):
        await feed({"message": _msg(text, mid=mid)})
    assert _deleted(session) == {510, 511}
    assert not await app.repo.count_punishments(GROUP)


async def test_only_confirmed_destinations_learn_after_delete(world):
    from sqlalchemy import select

    from bot.models import AdMark

    session, app, feed, _ = world
    repo = app.repo
    await repo.note_member(GROUP, 99123, "Helper", "promo_helper", is_bot=True)
    await repo.note_member(GROUP, 99124, "Person", "vasya")
    await repo.add_resource(GROUP, -1000123, "channel", "News", "https://t.me/newsfeed", ADMIN)
    await repo.add_resource(GROUP, -1000124, "group", "Deals", "https://t.me/deals_chat", ADMIN)
    for mid, addr in enumerate(("@vasya", "https://t.me/vasya", "@promo_helper", "@newsfeed"), 600):
        await feed({"message": _msg("Казино, подпишись " + addr, mid=mid)})
    await feed({"message": _msg("#реклама @deals_chat https://shop.example @vasya t.me/mystery", mid=604)})
    await feed({"message": _msg("t.me/newsfeed", mid=605)})
    await feed({"message": _msg("erid:AbC56789", mid=606)})
    assert _deleted(session) == {602, 603, 604, 606}
    async with repo._sm() as db:
        assert set(await db.scalars(select(AdMark.target))) == {"promo_helper", "newsfeed", "deals_chat"}


async def test_no_learning_on_failure_or_observation(world, monkeypatch):
    from unittest.mock import AsyncMock

    _, app, feed, _ = world
    marks = AsyncMock()
    monkeypatch.setattr(app.repo, "add_ad_marks", marks)
    await app.repo.note_member(GROUP, 99123, "Helper", "promo_helper", is_bot=True)
    await app.repo.update_group(GROUP, ads_observe=True)
    await feed({"message": _msg("#реклама @promo_helper")})
    await app.repo.update_group(GROUP, ads_observe=False)
    monkeypatch.setattr(app.gw, "delete_message", AsyncMock(return_value=False))
    await feed({"message": _msg("Казино, подпишись @promo_helper")})
    marks.assert_not_awaited()


def test_person_hidden_behind_link_and_verified_mention():
    from bot.services.adfilter import classify

    label = "https://casino.example"
    msg = _msg(
        label + " Казино, подпишись",
        entities=[MessageEntity(type="text_link", offset=0, length=len(label), url="tg://user?id=12345678")],
    )
    assert not classify(msg).is_ad
    for is_bot in (True, False):
        person = User(id=1234567, is_bot=is_bot, first_name="Sam", username="sam1234")
        msg = _msg(
            "Sam Казино, подпишись", entities=[MessageEntity(type="text_mention", offset=0, length=3, user=person)]
        )
        assert classify(msg).is_ad == is_bot


def test_job_pitch_needs_link_and_explicit_offer():
    from bot.services.adfilter import classify

    for text in (
        "Подработка без опыта, ежедневные выплаты! Переходи",
        "Підробіток без досвіду, оплата щодня! Переходь",
        "Remote work, daily payouts, no experience! Click here",
    ):
        assert not classify(_msg(text)).is_ad
        assert classify(_msg(text + " https://jobs.example")).is_ad
    assert not classify(_msg("Подработка без опыта https://jobs.example")).is_ad


def test_confirmed_button_target_on_labelled_ad():
    from bot.services.adfilter import classify

    msg = _msg("#реклама", markup=_kb("Подробнее", "https://t.me/partner_channel"))
    assert classify(msg, known={"partner_channel": "channel"}).targets == ("partner_channel",)
    assert classify(msg).targets == ()
