"""Проверка автора и общие функции обработки текста и ссылок.
Решение о рекламе принимает services.adfilter.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from urllib.parse import urlparse

from aiogram.types import InlineKeyboardMarkup, Message

# Категории не пересекаются. У корней перечислены окончания, произвольных
# продолжений нет. Числовой суффикс — часть того же слова, например «бонус100».
_CATEGORIES = {
    "gambling": (
        r"каз[иі]но|бездеп(?:озитный|озитний)?|став(?:ка|ки|ку|ок|ками)|букмекер(?:а|ы|ов|ів)?|слот(?:а|ы|и|ов|ах|ів)?|"
        r"джекпот(?:а|ы)?|фр[иі]сп[иі]н(?:ы|и|ов|ів)?|рулетк[аиу]|фрибет(?:ы|ов)?|"
        r"casino|kazino|jackpot|slots?|betting|sportsbook|free spins?|poker|bukmeker|dzhekpot|"
        r"1xbet|1win|pin-?up|melbet|mostbet|азино|bet365|ставь на спорт|делай ставки"
    ),
    "money": (
        r"заработ(?:ок|ка|ать|ай|айте)|зарабатывай(?:те)?|зароб(?:іток|ляй|ляйте|ити)|"
        r"доход(?:а|ы|ов)?|прибыль|прибуток|инвестици[ияю]|трейдинг|крипт[ауы]|криптовалют[ауы]|"
        r"депозит(?:а|у|ы|ов)?|биткоин(?:а|ы|ов)?|деньги|гроші|рублей|рубля|гривен|грн|"
        r"подработка|підробіток|ежедневные выплаты|оплата щодня|daily payouts|без вложений|без вкладень|работа на дому|удаленная работа|crypto|usdt|btc|ton|bitcoin|"
        r"earn|make money|cash|income|profit|payout|investment|deposit|kripto|кешбэк|кэшбэк|cashback"
    ),
    "promo": (
        r"реклам[ауы]|спонсор(?:а|ы)?|партнер(?:а|ы|ская|ский)?|промокод(?:а|у|ом|ы)?|"
        r"реферальн(?:ая|ой|ый|ому)|скид(?:к[аеиу]|кой|ок)|знижк[аиу]|акци[яиюй]|акці[яїю]|"
        r"распродаж[аиу]|бесплатн(?:о|ый|ая|ые|ую|ого)|безкоштовн(?:о|ий|а|і)|"
        r"бонус(?:а|ы|ом|ов|и|ів)?|розыгрыш(?:а|и)?|розіграш|подар(?:ок|ки|ков|унок)|"
        r"приз(?:ы|ов|а)?|премиум|подписчик(?:ов|и)?|підписник(?:ів|и)?|просмотр(?:ы|ов)|"
        r"без опыта|без досвіду|no experience|накрутк[ауи]|продвижение|раскрутка|раздаем|разыгрываем|роздаємо|"
        r"sponsor|sponsored|affiliate|partner|referral|promo(?: code)?|discount|sale|free|bonus|giveaway|"
        r"premium|prize|guaranteed|gift|reward|airdrop|coupon|voucher|followers|promokod|skidk|limited offer"
    ),
    "cta": (
        r"подпиш(?:ись|итесь)|подписывай(?:ся|тесь)|подписаться|підпиш(?:ись|іться)|підписуй(?:ся|тесь)|"
        r"підписатися|вступай(?:те)?|заходи(?:те)?|переходи(?:те)?|перей(?:ти|ди|дите)|переходь|переходьте|"
        r"присоединяй(?:ся|тесь)|приєднуйся|успей(?:те)?|жми(?:те)?|тисни|кликай|"
        r"заб(?:ери|ерите|ирай|ирайте|рать)|получ(?:и|ите|ай|айте|ить)|отрим(?:ай|ати|уй)|"
        r"запуст(?:и|ите|ить)|запускай|(?:за)?регистрируй(?:ся|тесь)|зарегистрироваться|"
        r"(?:за)?реєструй(?:ся|тесь)|зареєструватися|купи(?:те)?|покупай(?:те)?|закажи(?:те)?|"
        r"замовляй|замовте|выиграй|виграй|subscribe|follow|join|visit|click|launch|try|"
        r"claim|get|collect|grab|sign up|register|buy|order now|purchase|win|podpishis"
    ),
}
_WORDS = re.compile(
    r"(?<![\w#@/.])(?:" + "|".join(f"(?P<{k}>{v})" for k, v in _CATEGORIES.items()) + r")\d{0,12}(?!\w)"
)
_REPEAT = re.compile(r"([^\W\d_])\1{2,}")
_ADDRESS = re.compile(r"(?:https?://|tg://|www\.|t\.me/|(?<!\w)@[\w]+|\b[\w-]{1,63}\.[a-z]{2,12}\b)\S*", re.IGNORECASE)

# Пометки рекламы: одной достаточно.
_MARKER = re.compile(
    r"(?<![\w])erid(?:\s*[:=]\s*|\s+)[a-z0-9_-]{4,}|#(реклама|ad|ads|промо|promo|sponsored|партнерский)\b"
    r"|на правах рекламы|^\s*(реклама|advertisement)\s*[.:·•|-]?\s*$",
    re.IGNORECASE | re.MULTILINE,
)
_TG_LINK = re.compile(
    r"(?:https?://)?(?:www\.)?(?:t|telegram)\.(?:me|dog)/(\+[\w-]{6,}|joinchat/[\w-]{6,}|[a-z][a-z0-9_]{3,31})"
    r"|tg://resolve\?domain=([a-z][a-z0-9_]{3,31})|tg://join\?invite=([\w-]{6,})",
    re.IGNORECASE,
)
_WEB_LINK = re.compile(
    r"(?:https?://|www\.)[^\s<>\"')]+|\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,10}/[^\s<>\"')]*", re.IGNORECASE
)
_MENTION = re.compile(r"(?<![\w@/])@([a-z][a-z0-9_]{3,31})", re.IGNORECASE)
_INVISIBLE = dict.fromkeys(map(ord, "\u200b‌‍⁠﻿­"), None)
_TG_HOSTS = {"t.me", "telegram.me", "telegram.dog", "www.t.me"}
# Пути t.me, которые не имя чата.
_TG_SERVICE = {
    "share",
    "addstickers",
    "addemoji",
    "proxy",
    "socks",
    "iv",
    "setlanguage",
    "addtheme",
    "login",
    "confirmphone",
    "c",
    "boost",
    "giftcode",
    "invoice",
    "contact",
}


@dataclass
class Links:
    """Что есть в сообщении: чужие Telegram-цели («name» или «+invite») и сайты (домены)."""

    telegram: list[str] = field(default_factory=list)
    sites: list[str] = field(default_factory=list)


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).translate(_INVISIBLE).lower()
    return text.replace("ё", "е")


# Латиница и цифры, похожие на кириллицу: «кaзинo», «к@зин0».
_LOOKALIKE = str.maketrans(
    {
        "a": "а",
        "c": "с",
        "e": "е",
        "h": "н",
        "k": "к",
        "m": "м",
        "o": "о",
        "p": "р",
        "t": "т",
        "x": "х",
        "y": "у",
        "b": "в",
        "3": "з",
        "0": "о",
        "@": "а",
        "6": "б",
    }
)
_CYR = re.compile(r"[а-я]")
_MIXED = re.compile(r"[a-z0-9@]")
_TOKEN = re.compile(r"[\w@]+")
# «к а з и н о», «к.а.з.и.н.о», «к-а-з-и-н-о»: 4+ одиночных букв через разделитель.
_SPACED = re.compile(r"(?<!\w)(?:\w[ .\-_*·•|]+){3,}\w(?!\w)")


def deobfuscate(text: str) -> str:
    """Снять маскировку: склеить «к а з и н о», заменить латиницу внутри русских слов."""
    norm = _SPACED.sub(lambda m: re.sub(r"[ .\-_*·•|]", "", m.group(0)), normalize(text))

    def fix(m: re.Match) -> str:
        token = m.group(0)
        if not _CYR.search(token) or not _MIXED.search(token):
            return token
        stem = token.rstrip("0123456789")
        # Конечный ноль в к@зин0 заменяем, числовые коды после слов сохраняем.
        if len(token) - len(stem) >= 2 or _WORDS.fullmatch(token):
            return stem.translate(_LOOKALIKE) + token[len(stem) :]
        return token.translate(_LOOKALIKE)

    return _TOKEN.sub(fix, norm)


def categorized_words(text: str) -> dict[str, str]:
    """Один проход по восстановленному тексту. Адреса и их пути не являются словами."""
    visible = _ADDRESS.sub(" ", normalize(text))
    restored = deobfuscate(_REPEAT.sub(r"\1", visible))
    return {match[0]: match.lastgroup for match in _WORDS.finditer(restored) if match.lastgroup}


def ad_words(text: str) -> list[str]:
    return list(categorized_words(text))


def has_marker(text: str) -> bool:
    return bool(_MARKER.search(normalize(text)))


def is_bot_message(message: Message, own_bot_id: int) -> bool:
    """via_bot не меняет автора. sender_chat использует фиктивных пользователей."""
    user = message.from_user
    return bool(
        message.chat.type in ("group", "supergroup")
        and message.sender_chat is None
        and user
        and user.is_bot
        and user.id > 0
        and user.id != own_bot_id
        and user.id not in {1087968824, 136817688, 777000}
    )


def _buttons(markup: InlineKeyboardMarkup | None) -> list:
    if not isinstance(markup, InlineKeyboardMarkup):
        return []
    return [b for row in markup.inline_keyboard for b in row]


def _button_urls(message: Message) -> list[str]:
    urls = []
    for b in _buttons(message.reply_markup):
        if b.url:
            urls.append(b.url)
        if b.login_url:
            urls.append(b.login_url.url)
        if b.web_app:
            urls.append(b.web_app.url)
    return urls


def full_text(message: Message) -> str:
    """Текст, подпись и надписи на кнопках — призыв часто только на кнопке."""
    parts = [message.text or message.caption or ""]
    parts += [b.text for b in _buttons(message.reply_markup)]
    return "\n".join(p for p in parts if p)


def _tg_key(match: re.Match) -> str | None:
    name = match.group(1) or match.group(2)
    if match.group(3):
        return "+" + match.group(3)
    if not name:
        return None
    if name.lower().startswith("joinchat/"):
        return "+" + name.split("/", 1)[1]
    if name.startswith("+"):
        return name
    return None if name.lower() in _TG_SERVICE else name.lower()


def extract_links(message: Message, own: set[str]) -> Links:
    """Чужие Telegram-цели и сайты. own — имена, которые чужими не считаются
    (сам бот-отправитель, inline-бот, эта группа, наш бот), в нижнем регистре."""
    text = message.text or message.caption or ""
    entities = message.entities or message.caption_entities or []
    urls = _button_urls(message)
    for e in entities:
        if e.type == "text_link" and e.url:
            urls.append(e.url)
        elif e.type in ("url", "mention"):
            urls.append(e.extract_from(text))
    blob = "\n".join([text, *urls])

    links = Links()

    def add_tg(key: str | None) -> None:
        if key and key.lstrip("+").lower() not in own and key not in links.telegram:
            links.telegram.append(key)

    # Пересылка из чужого канала или группы — тоже ссылка на чужое.
    origin = getattr(message, "forward_origin", None)
    origin_chat = getattr(origin, "chat", None) or getattr(origin, "sender_chat", None)
    if origin_chat is not None and getattr(origin_chat, "username", None):
        add_tg(origin_chat.username.lower())
    for m in _TG_LINK.finditer(blob):
        add_tg(_tg_key(m))
    for m in _MENTION.finditer(blob):
        add_tg(m.group(1).lower())
    for m in _WEB_LINK.finditer(blob):
        raw = m.group(0)
        host = urlparse(raw if "://" in raw else "http://" + raw).hostname or ""
        host = host.lower().removeprefix("www.")
        if host and host not in _TG_HOSTS and host not in links.sites:
            links.sites.append(host)
    return links


def target_key(address: str) -> str | None:
    """Имя Telegram из адреса, без эвристик по окончанию bot."""
    if m := _MENTION.fullmatch(address.rstrip(".,!?:;)")):
        return m[1].lower()
    if m := _TG_LINK.match(address):
        return _tg_key(m)
    return None


def destination(address: str, kinds: dict[str, str]) -> tuple[bool, str | None]:
    """Допустимая ссылка и подтверждённая цель для обучения — разные вещи."""
    key = target_key(address)
    if key:
        kind = kinds.get(key)
        if kind in {"user", "own"} or (key.startswith("+") and key[1:].isdigit()):
            return False, None
        if kind in {"bot", "channel", "group"}:
            return True, key
        # Неизвестный @ник не заменяет ссылку. Неизвестные URL не запоминаем.
        return not address.startswith("@"), None
    if address.startswith("@"):
        return False, None
    url = urlparse(address if "://" in address else "https://" + address)
    host = (url.hostname or "").lower().removeprefix("www.")
    if url.scheme not in {"http", "https"} or "." not in host:
        return False, None
    if host in _TG_HOSTS:
        path = url.path.strip("/").split("/", 1)[0].lower()
        # Неизвестный путь допустим как URL, исключая контакты и служебные действия.
        return bool(path and path not in _TG_SERVICE and not path.startswith("+")), None
    return True, None
