"""Локальная оценка. Ни страницы ссылок, ни история отправителя не используются."""

from __future__ import annotations

import asyncio
import re
import unicodedata
from dataclasses import dataclass
from urllib.parse import unquote

from aiogram.types import Message

from .adconfig import MIXED_MIN, THRESHOLDS, WEIGHTS
from .ads import _buttons, categorized_words, destination, has_marker, target_key
from .cache import TTLCache


@dataclass(frozen=True)
class Decision:
    is_ad: bool
    score: int
    reasons: list[str]
    matched_features: list[str]
    action: str
    keep_reason: str = ""
    targets: tuple[str, ...] = ()
    suspicious: bool = False


def _pattern(words: str) -> re.Pattern:
    return re.compile(r"(?<!\w)(?:" + words + r")")


ACCESS = _pattern(
    r"чтобы (?:писать|войти|продолжить|отправлять|получить доступ)|обязательн|проверк[аиу] подписки|"
    r"для (?:входа|продолжения|отправки)|проверить подписку|я подписал|я підписа|i.ve joined|обов.язков|щоб (?:писати|увійти|продовжити)|"
    r"для доступу|перевірити підписку|to (?:continue|access|unlock|chat|post)|required|verify|alerts"
)

SIGNALS = {
    "subscribe": _pattern(
        r"подписаться|підписатися|подпиш(?:ись|итесь)|подписывай|вступай|підпиш|підписуй|приєднуй|join\b|subscribe\b|follow\b"
    ),
    "channel_pitch": _pattern(
        r"(?:подписаться|підписатися|подпишись|подпишитесь|подписывай(?:ся|тесь)|підпишись|підпишіться|підписуй(?:ся|тесь))"
        r"\s+на\s+(?:наш|мой|мій)\s+канал\b|(?:join|follow|subscribe to)\s+(?:my|our)\s+channel\b"
    ),
    "visit": _pattern(
        r"перейти\b|запустить\b|переходьте|переходи(?:те)?\b|перейди|заходи|запускай|запусти|жми|кликай|тисни|переходь|перейд[іи]|visit\b|click\b|launch\b|try\b"
    ),
    "claim": _pattern(
        r"забрать|получить|отримати|забери\b|забирай|получи(?:те)?\b|получай|отримай|отримуй|забер[іи]|claim\b|get\b|collect\b|grab\b"
    ),
    "signup": _pattern(
        r"зарегистрироваться|зареєструватися|регистрируй|зарегистрируй|реєструй|зареєструй|sign up|register\b"
    ),
    "project": _pattern(
        r"канал|спільнот|групп|груп[ауі]|бот[а-яі]*\b|сервис|про[еє]кт|channel|group\b|bot\b|service\b"
    ),
    "casino": _pattern(
        r"ставки\b|фрибет(?:ы|ов)?\b|ставь на спорт|делай ставки|казино|рулетк|джекпот|jackpot|1xbet|bet365|казіно|слот(?:а|ы|и|ов|ах|ів)?\b|букмекер|ставки на спорт|фриспин|casino|slots\b|betting|sportsbook|free spins|kazino"
    ),
    "praise": _pattern(r"лучш|топов|кращ|best\b|рекоменду|рекомендую|recommend"),
    "income": _pattern(r"зарабатывай|заработок|заработай|заробля|заробіт|earn\b|make money"),
    "recommend": _pattern(r"рекомендую|рекомендуем|рекомендуємо|we recommend|i recommend"),
    "job": _pattern(r"подработка|підробіток|remote work"),
    "payout": _pattern(r"ежедневные выплаты|оплата щодня|daily payouts"),
    "inexperienced": _pattern(r"без опыта|без досвіду|no experience"),
    "easy": _pattern(
        r"без вложений|без вкладень|в день|на день|щодня|daily|per day|no investment|without investment|пассивн"
    ),
    "free": _pattern(r"бесплатн|безкоштовн|free\b"),
    "prize_offer": _pattern(
        r"guaranteed (?:cash|prize|payout)|cash prize|денежный приз|грошовий приз|гарантированный выигрыш"
    ),
    "reward": _pattern(
        r"cash\b|prize\b|voucher\b|coupon\b|фриспін|приз\b|бонус|вознагражден|винагород|подар[оу]|скидк|знижк|premium|премиум|фриспин|депозит|bonus|discount|reward|gift|deposit|free spins|крипт|биткоин|bitcoin|гроші|деньги"
    ),
    "partner": _pattern(
        r"по моей ссылке|по нашему коду|спонсор|партн[её]р|реферал|рефераль|промокод|sponsor\b|affiliate|referral|promo code|partner\b"
    ),
    "sale": _pattern(r"покупайте|купи(?:те)?\b|покупай|закаж[иі]|замовляй|замовте|buy\b|order now|purchase\b"),
    "product": _pattern(r"продвижен|раскрут|підписник|подписчик|реклам[уы]|просмотр|followers|promotion|кур[с]|трафик"),
    "exchange": _pattern(
        r"за депозит|за подписку|за підписку|за регистрацию|за реєстрацію|при регистрац|за переход|for joining|for subscribing|on sign.?up|перв[а-я]{2,3} депозит|first deposit"
    ),
    "giveaway": _pattern(r"разыгрыва|розігру|розыгрыш|розіграш|выиграй|виграй|разда[её]|розда[єе]|giveaway|win\b"),
    "urgent": _pattern(r"срочно|успей|только сегодня|прямо сейчас|встигни|лише сьогодні|hurry|today only|right now"),
    "ad_tag": _pattern(
        r"#(?:реклама|ad|sponsored)\b|на правах рекламы|рекламная интеграция|sponsored by|"
        r"реклама(?:[.:]|[ \t]*\n)"
    ),
    "bonus_pitch": _pattern(
        r"(?:переходи(?:те)?|перейди(?:те)?|жми|кликай|переходь|тисни|click)\b"
        r"[^.!?\n]{0,40}\b(?:забери|забирай|получи(?:те)?|получай|отримай|забрати|claim|get)\b"
        r"[^.!?\n]{0,20}\b(?:бонус|скидк|знижк|подар[оу]|premium|премиум|bonus|discount|gift)"
    ),
    "erid": _pattern(r"erid[:= ]{1,4}[a-z0-9]{5,}"),
    "service": _pattern(
        r"свободный слот|слот для записи|забронировать слот|слот занят|начислен|подписка обязательна|подпишитесь для|подпишись для|активирован|зачислен|истекает|закончилась|для доступа|правила|подтверд|капч|captcha|баланс|подписка заканч|subscription expires|уведомлен|сповіщен|notifications|успешно|модерац|welcome|добро пожаловать"
    ),
    "game": _pattern(
        r"игр[аыеоу]|игров|гра\b|гри\b|монет|ежедневн[а-я]{1,4}\s+(?:бонус|наград|задани|вход|подар)|раунд|побед|daily bonus|coins|game\b|щоденний"
    ),
    "info": _pattern(
        r"результат[ыи] поиск|результати пошуку|search results|погод|статистик|прогноз|музык|music\b|трек|weather|новости"
    ),
    "support": _pattern(r"поддержк|документац|настройк|меню|support|settings|documentation|підтримк|налаштуван"),
    "reported": _pattern(
        r"не реклама|отключена|отключить рекламу|без рекламы|удалена|жалоба на|удалено за|запрещен|запрещён|запрещается|нарушение|найдено по запросу|результат[ыи] поиск|результати пошуку|search results|цитата|пример рекламы|example of an ad"
    ),
    "warning": _pattern(
        r"не подписаться|не переходить|не жать|не нажимай|не кликай|не перейд|не забери|никогда не|ни в коем случае|не регистрируй|не подписывай|не покупай|не забирай|не играй|мошенн|осторож|опасн|обман|развод|не (?:переход|жми|вер|подпиш|нажим)|шахра|обереж|scam|beware|warning|fraud|do not|don.t click"
    ),
}
MONEY = re.compile(r"\d[\d ,.]{0,12}(?:%|₽|руб|грн|₴|\$|usd|btc|ton\b|usdt|доллар)|[$€]\d")
LINK = re.compile(
    r"(?:https?://|tg://|t\.me/|www\.|(?<!\w)@[\w]{3}|\b[\w-]{1,63}\.[a-z]{2,12}\b)\S{0,2048}", re.IGNORECASE
)
SPACED = re.compile(r"(?<!\w)(?:\w[ ._*·|/-]{1,3}){3,63}\w(?!\w)")
RUN = re.compile(r"([^\W\d_])\1{2,}")
WORD = re.compile(r"[\w@]+")
LOOK = str.maketrans("aceopxykmtbhі03@", "асеорхукмтвніоза")
LATIN = str.maketrans("асеорхукі015", "aceopxykiols")
CYR = re.compile("[а-яіїє]")


def _clean(raw: str) -> str:
    text = unicodedata.normalize("NFKC", raw).casefold()
    return "".join(c for c in text if unicodedata.category(c) not in {"Cf", "Mn", "Cc"} or c in "\n\t")


def _fold(text: str) -> str:
    def fix(m):
        token = m[0]
        table = LOOK if len(CYR.findall(token)) >= len(token) / 2 else LATIN
        return token.translate(table)

    text = SPACED.sub(lambda m: "".join(c for c in m[0] if c.isalnum()), text)
    return WORD.sub(fix, RUN.sub(r"\1", text))


def _signals(text: str) -> set[str]:
    result = {k for k, pattern in SIGNALS.items() if pattern.search(text)}
    if MONEY.search(text):
        result.add("money")
    return result


def _evaluate(raw, button, urls, context, level, observe, kinds, unsolicited):
    # Адреса дают сведения об объекте, но слова из пути URL не являются призывами.
    combined = raw + "\n" + button
    links = []
    learned = set()
    for address in LINK.findall(combined) + urls:
        valid, key = destination(address, kinds)
        if valid:
            links.append(address)
        if key:
            learned.add(key)
    visible = LINK.sub(" ", combined)
    clean = _clean(visible)
    folded = _fold(clean)
    categories = set(categorized_words(clean).values())
    marker = has_marker(LINK.sub(" URL ", combined))
    direct = _signals(clean)
    s = direct | _signals(folded)
    targets = _clean(" ".join(unquote(u[:512]) for u in links)).replace("_", " ")
    target = _signals(targets)
    telegram = any(u.lower().startswith(("@", "tg://", "t.me/", "https://t.me/", "http://t.me/")) for u in links)
    project = "project" in s or telegram
    casino = "gambling" in categories or ("casino" in target and bool(s & {"signup", "claim", "visit"}))
    reward = bool(s & {"reward", "money"})
    action = bool(s & {"subscribe", "visit", "signup", "claim", "sale"})
    offer = reward and bool(s & {"exchange", "claim", "signup", "giveaway", "sale", "subscribe", "visit"})
    job_pitch = {"job", "payout", "inexperienced"} <= s and action
    income = job_pitch or ("income" in s and "easy" in s and ("money" in s or action))
    promo = "partner" in s and (project or offer or "signup" in s)
    sales = "sale" in s and ("product" in s or "partner" in s or "money" in s)
    # Одной ссылки или просьбы подписаться недостаточно. Учитываем и кнопки проверки доступа.
    pitch = (
        (telegram and "channel_pitch" in s)
        or project
        and (
            ("subscribe" in s and (offer or "praise" in s or "urgent" in s))
            or ("recommend" in s and "visit" in s and telegram)
        )
    )
    gambling = casino and (action or (reward and bool(s & {"praise", "exchange", "partner"})))
    giveaway = "giveaway" in s and reward and (project or "exchange" in s or action)
    disclosure = marker or "ad_tag" in s and ("erid" in s or bool(links) or (action and (reward or project)))
    # В коротких объявлениях предложение бывает только в кнопке или в подписи.
    bonus_pitch = "bonus_pitch" in s or (
        "signup" in s and "claim" in s and "reward" in s and ("exchange" in s or bool(links))
    )
    intent = (
        gambling
        or income
        or sales
        or pitch
        or giveaway
        or disclosure
        or ("prize_offer" in s and "claim" in s)
        or bonus_pitch
        or (promo and action)
        or ("exchange" in s and reward and (action or project))
    )
    negative = (context | s) & {"warning", "game", "service", "info", "support", "command"}
    # При минимальном наборе признаков призыв сам по себе не должен
    # поднимать оценку выше всех порогов. Смешанные сообщения считаем отдельно.
    basic = len(categories) == 2 and not negative and not disclosure
    features = {
        "basic_cta" if basic else "cta": action,
        "project": project and (action or giveaway or "exchange" in s),
        "gaming_offer": gambling,
        "income": income,
        "commerce": sales,
        "reward": reward,
        "partner": promo,
        "giveaway": giveaway or ("free" in s and reward and "exchange" in s),
        "incentive": "exchange" in s
        or (casino and "praise" in s)
        or "easy" in s
        or (pitch and "praise" in s)
        or ("product" in s and sales),
        "registration": "signup" in s and (casino or promo or reward),
        "disclosure": disclosure,
        "erid": disclosure and "erid" in s,
        "link": bool(links),
        "urgent": "urgent" in s,
        "masked": bool(s - direct) and intent,
        "button": bool(
            button
            and _signals(_fold(_clean(LINK.sub(" ", button))))
            & {"subscribe", "visit", "signup", "sale", "claim", "giveaway"}
        ),
    }
    matched = [k for k, present in features.items() if present]
    if negative:
        matched.append(min(sorted(negative), key=WEIGHTS.__getitem__))
    score = max(0, min(100, sum(WEIGHTS[k] for k in matched)))
    threshold = max(THRESHOLDS[level], MIXED_MIN if negative else 0)
    # Цитирование даже целого объявления в выдаче поиска не является интеграцией.
    quoted = "reported" in s or "reported" in context
    mixed_ok = (
        not negative
        or disclosure
        or (promo and offer)
        or (gambling and offer and "signup" in s)
        or (pitch and offer and telegram and "exchange" in s and "subscribe" in s)
    )
    # Явная маркировка — самостоятельное основание. Предупреждения, цитаты
    # и служебный контекст по-прежнему защищены.
    if marker and not negative and not quoted:
        score = 100
    reason = ""
    if "warning" in negative:
        reason = "предупреждение"
    elif quoted:
        reason = "цитата или служебная отметка"
    elif not marker and not links:
        reason = "нет подходящей ссылки или подтверждённого упоминания"
    elif not marker and len(categories) < 2:
        reason = "меньше двух категорий"
    elif not intent:
        reason = "нет рекламного намерения"
    elif not mixed_ok:
        reason = "смешанное сообщение без явной интеграции"
    elif score < threshold:
        reason = f"ниже порога {threshold}"
    suspicious = bool(unsolicited and links and not categories and not marker and reason)
    if suspicious:
        reason = "подозрительно — ссылка без рекламных слов"
    reasons = [f"{k} {WEIGHTS[k]:+}" for k in matched]
    reasons.extend(f"category={category}" for category in sorted(categories))
    if marker:
        reasons.append("явная маркировка")
    if reason:
        reasons.append(reason)
    decision_action = "keep" if reason else ("observe" if observe else "delete")
    return Decision(
        not reason,
        score,
        reasons,
        matched,
        decision_action,
        reason,
        tuple(sorted(learned)) if not reason else (),
        suspicious,
    )


# У длинного объявления предложение, преимущества и призыв часто в разных абзацах.
_PITCH_OPEN = _pattern(
    r"забудь(?:те)?\b|надоел[аио]?\b|устал[аи]?\s+от|попробуй(?:те)?\b|"
    r"забудьмо\b|набридл[аои]?\b|спробуй(?:те)?\b|forget\b|tired of\b|try our\b"
)
_PRODUCT = _pattern(r"бот(?:а|ом|ів|ы)?\b|серв[иі]с\b|bot\b|service\b")
_FEATURES = (
    _pattern(r"\d{1,4}\s+(?:рол|режим|уровн|рівн|roles|modes|levels)"),
    _pattern(r"перк[иі]|модиф[иі]катор|способност|здібност|perks|modifiers|abilities"),
    _pattern(r"ачивки|достижени|досягнен|сезон|рейтинг|турнир|турнір|ranking|achievements|seasons|leaderboard"),
    _pattern(r"мини-игр|міні-ігр|задани|завдан|квест|quests|challenges"),
)
_FAST_START = _pattern(
    r"(?:старт|запуск|начни|начните|почни|start|launch)\s+(?:за|in)\s+(?:\d{1,3}\s+)?(?:секунд|минут|хвилин|seconds|minutes)"
)
_NO_SIGNUP = _pattern(r"без регистраци|без реєстраці|no sign[ -]?up|no registration|without registration")
_AUDIENCE = _pattern(r"(?:тво|ваш)\w{0,3}\s+(?:груп|чат|компан|спільнот)|your (?:group|chat|community)")
_INSTALL = _pattern(r"(?:добав(?:ь|ьте|ить)|додай(?:те)?|додати|add)\b[^\n.!?]{0,40}\b(?:груп|чат|group|chat)")
_LIVE_GAME = _pattern(
    r"ваша роль|твой ход|ваш хід|игра началась|гра почалася|итоги игры|правила (?:игры|чата|гри|чату)|"
    r"до начала|игроков в лобби|ваша черга|your turn|your role|game (?:started|over|rules)|players joined"
)
_CITED = {"blockquote", "expandable_blockquote", "pre", "code"}


def _product_pitch(
    message: Message, cleaned: str, context: set[str], buttons: list, level: int, observe: bool
) -> Decision | None:
    if len(cleaned) < 120 or message.reply_to_message or message.forward_origin or message.quote:
        return None
    if context - {"game", "service"} or any(
        entity.type in _CITED for entity in message.entities or message.caption_entities or ()
    ):
        return None
    body = LINK.sub(" ", cleaned)
    head, tail = body[:240], body[-240:]
    if not (_PITCH_OPEN.search(head) and _PRODUCT.search(head)):
        return None
    # «Собери свои правила» описывает возможность игры. Инструкции и сводки не трогаем.
    if _LIVE_GAME.search(body) or SIGNALS["service"].search(body.replace("свои правила", "")):
        return None
    if not (_FAST_START.search(tail) and _NO_SIGNUP.search(tail)):
        return None
    if sum(bool(feature.search(body)) for feature in _FEATURES) < 2:
        return None
    if sum(any(feature.search(line) for feature in _FEATURES) for line in body.splitlines()) < 2:
        return None
    if not (
        _INSTALL.search(tail)
        or (_AUDIENCE.search(tail) and "👇" in tail)
        or any(b.url and _INSTALL.search(_clean(b.text)) for b in buttons)
    ):
        return None
    matched = ["product_pitch", "feature_list", "easy_start", "group_invite"]
    score = sum(WEIGHTS[key] for key in matched)
    if score < max(THRESHOLDS[level], MIXED_MIN):
        return None
    return Decision(True, score, ["рекламная презентация для групп"], matched, "observe" if observe else "delete")


def classify(message: Message, level: int = 0, observe: bool = False, known: dict[str, str] | None = None) -> Decision:
    if not message.from_user or not message.from_user.is_bot or message.sender_chat:
        return Decision(False, 0, [], [], "keep")
    kinds = dict(known or {})
    origin = message.forward_origin
    chat = getattr(origin, "chat", None) or getattr(origin, "sender_chat", None)
    if chat and chat.username and chat.type in {"group", "supergroup", "channel"}:
        kinds[chat.username.lower()] = "channel" if chat.type == "channel" else "group"
    reply = message.reply_to_message
    for user in (getattr(reply, "from_user", None), getattr(origin, "sender_user", None)):
        if user and user.username:
            kinds[user.username.lower()] = "bot" if user.is_bot else "user"
    raw = message.text or message.caption or ""
    hidden = []
    # Telegram измеряет позиции в UTF-16. Не принимаем подпись скрытой
    # ссылки за её фактический адрес, особенно у ссылок на людей.
    encoded = raw.encode("utf-16-le")
    chars = list(raw)
    for entity in message.entities or message.caption_entities or ():
        if entity.type not in {"text_link", "text_mention"}:
            continue
        start = len(encoded[: 2 * entity.offset].decode("utf-16-le"))
        label = entity.extract_from(raw)
        if entity.user and entity.user.username:
            name = entity.user.username.lower()
            kinds[name] = "bot" if entity.user.is_bot else "user"
            if entity.user.is_bot:
                hidden.append((start, "@" + name))
        if entity.url:
            hidden.append((start, entity.url))
        if entity.type == "text_mention" or LINK.search(label):
            chars[start : start + len(label)] = " " * len(label)
    raw = "".join(chars)
    for obj in (message.from_user, message.chat, message.via_bot):
        if obj and obj.username:
            kinds[obj.username.lower()] = "own"
    cleaned = _clean(raw)
    context = _signals(cleaned) & {"warning", "game", "service", "info", "support", "reported"}
    if message.reply_to_message and (message.reply_to_message.text or "").startswith("/"):
        context.add("command")
    buttons = _buttons(message.reply_markup)
    access_prompt = ACCESS.search(cleaned) or any(ACCESS.search(_clean(b.text)) for b in buttons)
    if access_prompt:
        context.add("service")

    def evaluate(start, button="", url=None):
        urls = [address for pos, address in hidden if start <= pos < start + 480]
        if url:
            urls.append(url)
        return _evaluate(raw[start : start + 480], button, urls, context, level, observe, kinds, reply is None)

    results = [evaluate(i) for i in range(0, max(1, len(raw)), 320)]
    for b in buttons:
        url = b.url or (b.login_url and b.login_url.url) or (b.web_app and b.web_app.url)
        results.append(evaluate(max(0, len(raw) - 480), b.text, url))
    best = max(results, key=lambda r: (r.is_ad, r.suspicious, r.score, len(r.targets)))
    if best.is_ad or access_prompt:
        return best
    return _product_pitch(message, cleaned, context, buttons, level, observe) or best


class AdFilter:
    def __init__(self, repo=None):
        self.repo = repo
        self.seen = TTLCache[bool](max_size=20000)
        self.last = TTLCache[str](max_size=5000)

    def record(self, message: Message, outcome: str) -> None:
        # Только ID и результат, без текста, адресов и сведений об отправителе.
        self.last.set(message.chat.id, f"№{message.message_id} · {outcome}", 3600)

    async def check(self, message, group):
        known = {}
        if self.repo:
            addresses = LINK.findall(message.text or message.caption or "")
            addresses.extend(e.url for e in message.entities or message.caption_entities or () if e.url)
            for button in _buttons(message.reply_markup):
                addresses.extend(LINK.findall(button.text))
                for obj in (button, button.login_url, button.web_app):
                    if obj and obj.url:
                        addresses.append(obj.url)
            names = {key for address in addresses if (key := target_key(address))}
            if names:
                known = await self.repo.ad_target_kinds(group.chat_id, names)
                for resource in await self.repo.list_resources(group.chat_id):
                    if resource.kind in {"group", "channel"} and (name := target_key(resource.url)) in names:
                        known.setdefault(name, resource.kind)
        return await asyncio.to_thread(classify, message, group.ads_level, group.ads_observe, known)
