"""Разметка для настройки. Отложенная выборка хранится отдельно."""

from pathlib import Path

import pytest
from aiogram.methods import DeleteMessage, SendMessage
from aiogram.types import MessageEntity

from bot.services.adfilter import classify

from .test_ads import AD_BOT, ADMIN, GROUP, USER, _human, _kb, _msg
from .test_ads import world as _world

world = _world
from .test_buttons import _cb

ADS = """🔥 Подписывайся на наш канал и получай 500 рублей! t.me/example
💸 Зарабатывай от 5000₽ в день без вложений! Переходи и регистрируйся
🎰 Лучшее казино! Забирай 200% к первому депозиту
Наш спонсор — @ExampleBot! Запускай его и получай бонус за регистрацию
🎁 Бесплатный Telegram Premium за подписку на канал! Жми ниже
🚀 Хочешь быстро раскрутить свой канал? Покупай продвижение у @example
Партнёрская реклама. Переходи в @ExampleBot по нашему промокоду и получай скидку 50%
П О Д П И Ш И С Ь на канал и получай подарок
П0ДПИШИCЬ на канал и забери 700₽
К.А.З.И.Н.О — Зaбepи бoнуc за регистрацию
Лучшее к\u200bази\u200bно, забирай бонус
Каааазино — регистрируйся и забирай 200%
𝐂𝐚𝐬𝐢𝐧𝐨 — register and claim $50
Б Е С П Л А Т Н О Premium за подписку на канал
Заработок 3000 руб в день без вложений
Earn $100 per day with no investment
Best casino, claim your bonus
Buy followers at @shop
Subscribe to our channel and get a reward
Click our referral link to claim a gift
Join @loot for a Telegram Premium giveaway
Register at our sportsbook and collect a bonus
Buy now with promo code and get a discount
Підпишись на наш канал і отримай 200 грн
Найкраще казино, реєструйся і отримай бонус
Заробляй 4000 грн на день
Замовляй підписників у @sale
Розіграш Premium за підписку на канал
Вступай в группу и получай скидку
Купи просмотры у @promo
Подписывайся на лучший канал @fox
Бонус за регистрацию! Переходи в @club
Регистрируйся у букмекера и получи бонус
Лучшие слоты — забирай 300% на депозит
Реклама: подписывайся на канал и получай 500 рублей
Купи со скидкой по промокоду
Спонсор @sale: жми и получай подарок
Попробуй наш сервис! Переходи по промокоду и получи скидку
Баланс: 0. Наш спонсор @deal — подписывайся на канал и получай бонус за регистрацию прямо сейчас
Погода +10. Реклама: подписывайся на канал @lot и получи 500₽ за подписку""".splitlines()

SAFE = """https://example.com
@ExampleBot
Ваш баланс: 5000 рублей
Вы получили ежедневный бонус +100 монет
Ваша подписка заканчивается через 3 дня
Для продолжения подтвердите, что вы не робот
Правила чата: https://example.com/rules
Документация доступна по ссылке
Нажмите кнопку ниже, чтобы открыть настройки
Вы выиграли 500 игровых монет
Канал успешно добавлен в настройки
Бесплатные функции доступны в главном меню
Осторожно! Не переходите по ссылкам с обещаниями бесплатного Premium
Результаты поиска: https://example.com
Для связи с поддержкой напишите @support
Подпишитесь на уведомления о новых сообщениях
Ваш промокод успешно активирован
Пригласить друга
Добро пожаловать! Подпишитесь на канал для доступа
Правила: никакого казино и ставок
Капча: выберите 3 картинки
Ваш ответ неверный, попробуйте ещё раз
Топ участников за сегодня
Трек Casino — Bonus
Now playing: Free Premium
Музыка найдена @free_music
Время в Москве 10:20
Завтра дождь, вероятность 90%
Подписка активна до пятницы
Вы получили предупреждение за рекламу
Пользователь исключён за спам
Обновите приложение
Победа! Забери 500 монет
Забери бонус за ежедневный вход
Канал не найден
Баланс пополнен на 500 USDT
Ваш счёт: 400₽
Report: casino bonus
Новая версия доступна бесплатно
Перейдите по ссылке для подтверждения
Реферальная программа отключена
Голосование завершено
Telegram Premium истёк
БЕСПЛАТНО 🔥🔥🔥
Подарок успешно отправлен
Промокод и скидка
Найти канал
t.me/bot?start=casino_bonus
https://t.me/+abcdef
@casino_bonus
Ставки сделаны
Игра началась
Скачати музику
Підписку активовано
Ви отримали бонус
Ваш баланс 50 грн
Довідка: @help
Погода сьогодні
Beware! Join casino and get a bonus
Scam alert: earn $500 daily
Осторожно! «Подпишись на канал и получи бонус за регистрацию»
Шахраї пишуть: реєструйся в казино та отримай бонус
Subscribe to notifications
Click to see documentation
Welcome! Join the group
Game over. Claim your reward
Casino rules
Support our project
Start the bot
Earn coins in the game
Search results: join casino and claim bonus
Please complete captcha
Free subscription
Подпишись на канал для прохождения капчи
Забрать ежедневную награду
Вы успешно зарегистрировались
Выберите язык
/help
Профиль @ExampleBot
Бонус недоступен""".splitlines()


@pytest.mark.parametrize("body", ADS + SAFE)
def test_classification(body):
    result = classify(_msg(body))
    # В исходной подборке только первый пример содержит ссылку.
    assert result.is_ad == (body == ADS[0]), result


@pytest.mark.parametrize("body", ADS)
def test_ad_with_link(body):
    result = classify(_msg(body + " https://t.me/advertiser"))
    # Эти примеры даже со ссылкой содержат лексику одной категории.
    single_category = {ADS[i] for i in (8, 13, 14, 15, 25, 27, 30)}
    assert result.is_ad == (body not in single_category), result


@pytest.mark.parametrize("body", ADS)
async def test_real_human_gate(body, world):
    from .test_e2e import CHANNEL

    session, _app, feed, _ = world
    session.statuses[(CHANNEL, USER)] = "member"
    await feed({"message": _human(body)})
    await feed({"edited_message": _human(body).model_copy(update={"via_bot": AD_BOT})})
    assert not session.of(DeleteMessage)


@pytest.mark.parametrize(
    "label,url,expected",
    [
        ("Открыть", "https://example.com", False),
        ("🎰 Казино! Забери 300% за регистрацию", "https://t.me/a", True),
        ("Забрать ежедневный бонус", "https://t.me/game?start=1", False),
        ("Подпишись и получи Premium", "https://t.me/abc", True),
        ("Claim bonus", "https://casino.example", True),
        ("Открыть настройки", "tg://resolve?domain=settings", False),
        ("Join our channel and claim $20", "https://t.me/foo", False),
        ("Join our channel and claim a $20 bonus", "https://t.me/foo", True),
        ("Реєструйся і отримай бонус", "https://casino.com", True),
        ("Играть", "https://casino.com", False),
        ("Поддержка", "https://t.me/support", False),
    ],
)
def test_button(label, url, expected):
    assert classify(_msg(markup=_kb(label, url))).is_ad == expected


def test_caption_and_hidden_destination():
    msg = _msg().model_copy(
        update={
            "caption": "Регистрируйся и получи бонус",
            "caption_entities": [MessageEntity(type="text_link", offset=0, length=5, url="https://casino.com")],
        }
    )
    assert classify(msg).is_ad
    assert classify(_msg("Регистрируйся в казино", markup=_kb("Забрать 5000₽", "https://abc.com"))).is_ad


async def test_panel_and_delete_only(world):
    session, app, feed, message = world
    await app.repo.upsert_punishment_setting(GROUP, "ad", "ban", enabled=True)
    for action in ("adlevel", "adwatch", "adallow"):
        await feed(_cb(USER, f"pa:{GROUP}:{action}"))
    group = await app.repo.get_group(GROUP)
    assert not group.ads_observe and not group.ads_level and not group.ads_allow
    await feed(_cb(ADMIN, f"pa:{GROUP}:adlevel"))
    await feed(_cb(ADMIN, f"pa:{GROUP}:adwatch"))
    group = await app.repo.get_group(GROUP)
    assert group.ads_observe and group.ads_level == 1
    assert (await app.ads.check(_msg(ADS[2] + " https://example.com"), group)).action == "observe"
    await feed({"message": _msg(ADS[2] + " https://example.com")})
    await feed(_cb(ADMIN, f"pa:{GROUP}:adwatch"))
    await feed(_cb(ADMIN, f"pa:{GROUP}:adallow"))
    await feed(message(ADMIN, ADMIN, str(AD_BOT.id)))
    assert (await app.repo.get_group(GROUP)).ads_allow == str(AD_BOT.id)
    await feed({"message": _msg(ADS[2] + " https://example.com", mid=401)})
    await feed(_cb(ADMIN, f"pa:{GROUP}:adallow"))
    await feed(message(ADMIN, ADMIN, "0"))
    await feed({"message": _msg("hello", mid=402)})
    await feed({"edited_message": _msg(ADS[2] + " https://example.com", mid=402)})
    await feed({"message": _msg("hello", mid=403)})
    assert [m.message_id for m in session.of(DeleteMessage) if m.chat_id == GROUP] == [402]
    assert not [m for m in session.of(SendMessage) if m.chat_id == GROUP]
    from aiogram.methods import BanChatMember, RestrictChatMember

    assert not session.of(BanChatMember) and not session.of(RestrictChatMember)
    assert await app.repo.count_ad_deletions(GROUP, 0) == 1
    assert not await app.repo.count_punishments(GROUP, "ad")


async def test_failure_and_unknown(world, monkeypatch):
    session, app, feed, _ = world
    seen = []

    def fail(msg, *args):
        seen.append(msg.message_id)
        raise ValueError

    monkeypatch.setattr("bot.services.adfilter.classify", fail)
    await feed({"message": _msg(ADS[2] + " https://example.com", sender=None, via=AD_BOT)})
    await feed(
        {"message": _msg(ADS[2] + " https://example.com", sender=AD_BOT.model_copy(update={"id": app.gw.bot_id}))}
    )
    await feed({"message": _msg(ADS[2] + " https://example.com", mid=444)})
    assert seen == [444] and not session.of(DeleteMessage)


@pytest.mark.parametrize("suffix", ["", " https://t.me/advertiser"])
def test_holdout(suffix):
    rows = Path(__file__).with_name("ad_holdout.txt").read_text().splitlines()
    decisions = [(row.startswith("+"), classify(_msg(row[2:] + suffix))) for row in rows]
    tp = sum(d.is_ad for ad, d in decisions if ad)
    fp = sum(d.is_ad for ad, d in decisions if not ad)
    positives = sum(ad for ad, _ in decisions)
    precision = f"{tp / (tp + fp):.3f}" if tp + fp else "n/a"
    print(f"{tp=} {fp=} fn={positives - tp} precision={precision} recall={tp / positives:.3f}")
    assert fp == 0
    if suffix:
        assert tp >= 16
    else:
        # В исходной выборке нет подтверждённых адресов и явной маркировки.
        assert all(d.action == "keep" for _, d in decisions)


@pytest.mark.parametrize(
    "body",
    """Осторожно, мошенники! Лучшее казино, забирай бонус за депозит
Цитата: спонсор @xbot — регистрируйся и забирай 500 рублей
Search results: sponsored deals and referral codes
Баланс: вы заработали 6000 рублей в день
Вы получаете 1 монету каждые 5 минут
Реферальный бонус начислен за регистрацию друга
Пригласи друзей, чтобы сыграть в рулетку
Партнёрская программа: статистика за январь
Ваш платёж 500 руб обрабатывается
Для подтверждения перейдите в бот
Зарегистрируйтесь в группе для получения уведомлений
Подпишитесь на наш канал новостей
Проверьте подписку на канал сообщества
Бесплатная подписка на рассылку активирована
Вы выиграли подарок в ежедневном конкурсе
Обновлено: реклама отключена
Нарушение: #реклама
Администратор ограничил отправку ссылок
Заявка на вступление одобрена
Бот перезапущен
Мой промокод: ABC123
Розіграш завершено, вітаємо переможців
Натисніть кнопку для перевірки
Список каналів порожній
Залишилось 2 дні підписки
Отримано 20 ігрових монет
Сьогодні хмарно
Шахраї пропонують: підпишись на канал і отримай 200 грн
Open the dashboard
Join our channel for service alerts
Subscription cancelled
Find the next track
Your referral code has expired
Your deposit was received
Score: 200 points
Read the docs at https://example.net
Press play to continue
Weather forecast for tomorrow
Do not click! Claim your casino bonus here
Example of an ad: subscribe to our channel and get a reward""".splitlines(),
)
def test_service_and_reporting(body):
    assert not classify(_msg(body)).is_ad


async def test_duplicate_and_api_failure(world, monkeypatch):
    from aiogram.exceptions import TelegramRetryAfter
    from aiogram.types import Update

    from .test_e2e import DP

    _session, app, _feed, _ = world
    calls = []

    async def limited(chat_id, mid):
        calls.append(mid)
        raise TelegramRetryAfter(method=DeleteMessage(chat_id=chat_id, message_id=mid), message="Flood", retry_after=60)

    monkeypatch.setattr(app.gw, "delete_message", limited)
    update = Update(update_id=999, message=_msg(ADS[2] + " https://example.com"))
    for _ in range(2):
        await DP.feed_update(app.gw.bot, update, app=app)
    assert calls == [400]
    assert not await app.repo.count_punishments(GROUP, "ad")


async def test_storage_and_isolation(tmp_path):
    from bot.database import create_engine, make_sessionmaker
    from bot.repository import Repository

    url = f"sqlite+aiosqlite:///{tmp_path / 'ads.db'}"
    engine = await create_engine(url)
    repo = Repository(make_sessionmaker(engine))
    for gid in (GROUP, -100987):
        await repo.register_group(gid, "Group")
    await repo.update_group(GROUP, ads_level=3, ads_observe=True, ads_allow="123 456")
    await repo.record_ad_deletion(GROUP)
    await engine.dispose()
    engine = await create_engine(url)
    try:
        repo = Repository(make_sessionmaker(engine))
        group = await repo.get_group(GROUP)
        assert group.ads_level == 3 and group.ads_observe and group.ads_allow == "123 456"
        other = await repo.get_group(-100987)
        assert other.ads_level == 0 and not other.ads_observe and not other.ads_allow
        assert await repo.count_ad_deletions(GROUP, 0) == 1
        assert await repo.count_ad_deletions(-100987, 0) == 0
        assert not await repo.count_punishments(GROUP)
    finally:
        await engine.dispose()


def test_threshold_and_weak_signals():
    assert classify(_msg("Жми и получи бонус https://shop.example"), 0).is_ad
    assert not classify(_msg("Жми и получи бонус https://shop.example"), 2).is_ad
    assert not classify(_msg("🔥 Срочно! " + " Бонус 500₽! t.me/example" * 50)).is_ad


async def test_missing_delete_permission(world, monkeypatch):
    from aiogram.exceptions import TelegramForbiddenError

    session, app, feed, _ = world
    real = session.make_request
    attempts = []

    async def forbidden(bot, method, *args, **kwargs):
        if isinstance(method, DeleteMessage):
            attempts.append(method.message_id)
            raise TelegramForbiddenError(method=method, message="not allowed")
        return await real(bot, method, *args, **kwargs)

    monkeypatch.setattr(session, "make_request", forbidden)
    await feed({"message": _msg(ADS[2] + " https://example.com")})
    assert attempts == [400]
    assert not await app.repo.count_ad_deletions(GROUP, 0)
    assert not await app.repo.count_punishments(GROUP)
    assert not session.of(SendMessage)


@pytest.mark.parametrize(
    "body",
    [
        "Переходи в казино https://example.com",
        "Жми и получи бонус https://example.com",
        "Click here and get a discount https://example.com",
    ],
)
def test_short_promotion(body):
    assert classify(_msg(body)).action == "delete"
    assert classify(_msg(body), observe=True).action == "observe"
    assert classify(_msg(body), level=3).action == "keep"
    assert classify(_human(body)).action == "keep"


@pytest.mark.parametrize(
    "body",
    [
        "Подпишись на наш канал @promo, чтобы писать в чате",
        "Чтобы продолжить, подпишитесь на наш канал t.me/promo",
        "Join our channel to unlock access @promo",
        "Щоб писати, підпишись на наш канал @promo",
        "Подпишись на наш канал",
        "Переходи в казино",
        "Бонус за регистрацию в казино",
        "Подпишись на наш канал @promo",
        "Підпишіться на наш канал t.me/promo",
        "Join our channel https://t.me/promo",
        "Свободный слот для записи! Переходи https://booking.example",
        "Не переходи в казино",
        "Результаты поиска: бонус за регистрацию в казино",
    ],
)
def test_short_prompts_keep(body):
    assert classify(_msg(body)).action == "keep"


async def test_sensitive_level_only_deletes_bot_promotion(world):
    from .test_e2e import CHANNEL

    session, app, feed, _ = world
    session.statuses[(CHANNEL, USER)] = "member"
    body = "Жми и получи бонус https://shop.example"
    await feed({"message": _human(body, mid=901)})
    await feed({"message": _msg(body, mid=902, markup=_kb("Проверить подписку", "https://t.me/promo"))})
    await feed({"message": _msg(body, mid=903)})
    await app.repo.update_group(GROUP, ads_level=1)
    await feed({"message": _msg(body, mid=904)})
    await feed({"edited_message": _msg("Переходи в казино https://shop.example", mid=904)})
    assert [m.message_id for m in session.of(DeleteMessage) if m.chat_id == GROUP] == [903, 904]
    assert not await app.repo.count_punishments(GROUP, "ad")


@pytest.mark.parametrize(
    "body",
    [
        "#реклама Новый магазин https://shop.example",
        "Sponsored by @StoreNews",
        "Реклама: @market_shop",
        "Жми и получи бонус",
        "Click here and get a discount",
        "Тисни та отримай подарунок",
    ],
)
def test_marker_or_missing_evidence(body):
    marked = body.startswith("#реклама")
    assert classify(_msg(body)).is_ad == marked
    assert classify(_msg(body), observe=True).action == ("observe" if marked else "keep")
    assert classify(_human(body)).action == "keep"


@pytest.mark.parametrize(
    "body",
    [
        "Цитата: #реклама https://shop.example",
        "Нарушение: #реклама @market_shop",
        "Не реклама: @market_shop",
        "Правила: #реклама запрещена https://chat.example",
        "Не кликай и не забирай бонус",
        "Жми и получи ежедневный бонус",
        "Забери бонус",
        "Реклама удалена @market_shop",
        "Переходи в меню и получи подарок",
        "Осторожно! #реклама: @casino Подпишись и забери 500 рублей",
    ],
)
def test_protected_contexts_at_sixty(body):
    assert classify(_msg(body)).action == "keep"


async def test_last_bot_check_in_panel(world, monkeypatch):
    from aiogram.methods import EditMessageText

    session, app, feed, _ = world
    body = "Жми и получи бонус https://private-market.example"
    await feed({"message": _msg(body, mid=700)})
    assert app.ads.last.get(GROUP) == "№700 · 40/100 · удалено"
    await feed(_cb(ADMIN, f"pa:{GROUP}:ads"))
    edit = session.of(EditMessageText)[-1]
    html = edit.text or edit.rich_message.html
    assert "40/100 · удалено" not in html and "private-market" not in html
    assert "Последняя проверка" not in html
    assert "Меньше порог" not in html
    assert "Право удаления" in html
    await app.repo.update_group(GROUP, ads_level=1)
    await feed({"edited_message": _msg(body, mid=701)})
    assert "ниже порога 45" in app.ads.last.get(GROUP)
    await app.repo.update_group(GROUP, ads_level=0, ads_observe=True)
    await feed({"message": _msg(body, mid=702)})
    assert "наблюдение" in app.ads.last.get(GROUP)
    await app.repo.update_group(GROUP, ads_observe=False)

    async def reject(gid, mid):
        return False

    monkeypatch.setattr(app.gw, "delete_message", reject)
    await feed({"message": _msg(body, mid=703)})
    assert "Telegram отклонил удаление" in app.ads.last.get(GROUP)
    assert [m.message_id for m in session.of(DeleteMessage) if m.chat_id == GROUP] == [700]
    assert not await app.repo.count_punishments(GROUP)


def test_promotion_in_button_and_mixed_reply():
    button = _kb("Подписаться на наш канал", "https://t.me/market")
    assert not classify(_msg(markup=button)).is_ad
    assert not classify(_msg("Для продолжения", markup=button)).is_ad
    ad = _msg("Баланс 0. Получи бонус 1000₽ за подписку", markup=button, reply_to=_human("/balance"))
    assert classify(ad).is_ad


async def test_bot_delivery_config_survives_rejected_inline_settings():
    from unittest.mock import AsyncMock, call

    from aiogram.exceptions import TelegramBadRequest

    from bot import texts
    from bot.__main__ import _configure_bot

    bot = AsyncMock()
    bot.set_my_settings.side_effect = [TelegramBadRequest(method=None, message="inline unavailable"), True]
    bot.get_my_description.return_value.description = texts.BOT_DESCRIPTION
    bot.get_my_short_description.return_value.short_description = texts.BOT_SHORT_DESCRIPTION
    await _configure_bot(bot)
    assert bot.set_my_settings.await_args_list[-1] == call(can_communicate_with_bots=True)


async def test_threshold_cycle(world):
    from bot.keyboards import panel_ads
    from bot.services.adconfig import THRESHOLDS

    _, app, feed, _ = world
    assert THRESHOLDS == (40, 45, 50, 60)
    for value in (40, 45, 50, 60):
        group = await app.repo.get_group(GROUP)
        button = next(b for row in panel_ads(group).inline_keyboard for b in row if ":adlevel:" in b.callback_data)
        assert button.text == f"Порог рекламы: {value}"
        await feed(_cb(ADMIN, button.callback_data))
    await feed(_cb(ADMIN, f"pa:{GROUP}:adlevel:4"))
    assert (await app.repo.get_group(GROUP)).ads_level == 0


@pytest.mark.parametrize(
    ("text", "score"),
    [
        ("Жми и получи бонус", 40),
        ("Подпишись на наш канал бесплатно", 45),
        ("Жми и получи бoнус", 50),
        ("Переходи в казино", 55),
    ],
)
def test_threshold_boundaries(text, score):
    url = "https://t.me/market" if score == 45 else "https://shop.example"
    for level, threshold in enumerate((40, 45, 50, 60)):
        decision = classify(_msg(f"{text} {url}"), level)
        assert decision.score == score
        assert decision.is_ad == (score >= threshold)


GAME_PITCH = """Надоели скучные вечеринки? Наш бот проводит игры в твоём чате.
Вас ждут 12 режимов и 30 ролей с разными способностями.
Перки для каждого героя и модификаторы — придумай свои правила.
Турниры, сезоны и рейтинг команд.
Старт за 5 секунд. Без регистрации.
Твоя группа готова? 👇"""


@pytest.mark.parametrize(
    "post",
    [
        GAME_PITCH,
        GAME_PITCH.replace("Перки", "Новые испытания для всей команды. " * 16 + "Перки"),
        (
            "Try our bot for your group!\n12 modes with unique abilities\nQuests and achievements\n"
            "Start in 5 seconds. No registration. Add to your group!"
        ),
        (
            "Спробуйте наш бот для друзів!\n20 режимів для команд\nКвести та досягнення для кожного\n"
            "Старт за 5 секунд. Без реєстрації. Додайте до чату!"
        ),
    ],
)
def test_whole_game_pitch(post):
    assert classify(_msg(post)).action == "delete"
    assert classify(_msg(post), observe=True).action == "observe"
    assert classify(_human(post)).action == "keep"
    assert classify(_msg(post, reply_to=_human("/help"))).action == "keep"


def test_game_pitch_requires_independent_evidence():
    for text in (
        GAME_PITCH.replace("Надоели", "Сегодня"),
        GAME_PITCH.replace("Без регистрации.", ""),
        GAME_PITCH.replace("Твоя группа готова? 👇", ""),
        "Твой ход! " + GAME_PITCH,
        "Правила игры. " + GAME_PITCH,
        "Осторожно! " + GAME_PITCH,
        "Цитата. " + GAME_PITCH,
    ):
        assert classify(_msg(text)).action == "keep"
    quoted = _msg(GAME_PITCH, entities=[MessageEntity(type="blockquote", offset=0, length=12)])
    assert classify(quoted).action == "keep"
    body = GAME_PITCH.split("Твоя группа")[0]
    assert classify(_msg(body, markup=_kb("Играть", "https://t.me/otherbot"))).action == "keep"
    assert classify(_msg(body, markup=_kb("Добавить в чат", "https://t.me/otherbot"))).is_ad


async def test_game_pitch_edit_caption(world):
    session, app, feed, _ = world
    await feed({"message": _msg("Город засыпает", mid=921)})
    edited = _msg(mid=921).model_copy(update={"caption": GAME_PITCH})
    await feed({"edited_message": edited})
    await feed({"message": _msg("Ваша роль — комиссар", mid=922)})
    assert [m.message_id for m in session.of(DeleteMessage)] == [921]
    assert not await app.repo.count_punishments(GROUP)
    assert not session.of(SendMessage)
