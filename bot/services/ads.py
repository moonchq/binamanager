"""Распознавание рекламы в сообщениях других ботов (бета).

Проверяются только сообщения ботов: отправленные самим ботом или
пользователем через inline-бота («via @bot»). Сообщения людей не трогаем — в том
числе анонимных админов и постов от имени канала (Telegram подписывает их
служебными ботами @GroupAnonymousBot и @Channel_Bot).

Реклама — это бот, который ведёт людей на чужое. Что считается (по порядку):
  1. ссылка, которую уже удаляли как рекламу в других группах (бот учится);
  2. пометка рекламы: «#реклама», «erid: …», «На правах рекламы», строка «Реклама»;
  3. два рекламных слова сразу («казино» + «подпишись»…; в тексте, на кнопках и в самих
     ссылках — @casino_bonus). Маскировка не помогает: «к а з и н о», «кaзинo» с латинскими
     буквами, «к@зин0» и транслит «kazino» распознаются;
  4. ссылка на чужой канал, группу или бота (t.me, @упоминание, приглашение, кнопка,
     пересылка из чужого канала), если:
     — там, куда ведёт ссылка, рекламное слово (название и описание смотрим на t.me), или
     — бот написал сам, без запроса (не ответ человеку и никто не звал ботов последнюю минуту), или
     — в сообщении есть рекламное слово;
  5. ссылка на сайт + рекламное слово, если бот написал сам, без запроса.
Ссылка на самого бота, эту группу или обычный сайт в ответ на просьбу — не реклама:
игры, музыка, видео остаются.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from urllib.parse import urlparse

from aiogram.types import InlineKeyboardMarkup, Message

# Частые слова рекламы (корни после нормализации: нижний регистр, ё → е).
# Ищутся с начала слова: «акци» не находится в «реакция».
KEYWORDS: tuple[str, ...] = (
    # азарт
    "казино", "casino", "ставк", "букмекер", "слот", "джекпот", "jackpot", "фриспин", "рулетк", "betting",
    # деньги и крипта
    "заработ", "доход", "пассивн", "инвест", "трейд", "крипт", "crypto", "usdt", "airdrop", "биткоин", "bitcoin",
    "без вложений", "earn",
    # транслит и бренды казино/букмекеров
    "kazino", "stavk", "zarabot", "kripto", "promokod", "podpish", "skidk", "bukmeker", "dzhekpot",
    "1xbet", "1win", "pinup", "pin-up", "melbet", "mostbet", "азино",
    # промо
    "реклам", "спонсор", "sponsor", "партнер", "промокод", "promo", "скидк", "discount", "акци", "распродаж",
    "sale", "бесплатн", "free", "бонус", "bonus", "розыгрыш", "giveaway",
    # призыв
    "подпишис", "подписывайс", "подписат", "subscribe", "переходи", "перейди", "заходи", "вступай",
    "присоединяйс", "join now", "успей", "только сегодня", "по ссылке",
    "лучший канал", "наш канал", "в нашем канале", "наш бот", "новый канал",
    # прочее
    "знакомств", "интим", "эскорт", "onlyfans", "18+", "накрутк", "работа на дому", "удаленная работа",
)
# Не внутри @имени и ссылки: слова в именах ссылок считаются отдельно (adfilter).
_KEYWORDS_RE = [re.compile(r"(?<![\w#@/.])" + re.escape(k) + r"\w*") for k in KEYWORDS]

# Пометки рекламы: одной достаточно.
_MARKER = re.compile(
    r"(?<![\w])erid\s*[:=]?\s*[a-z0-9]{4,}|#(реклама|ad|ads|промо|promo|sponsored|партнерский)\b"
    r"|на правах рекламы|^\s*(реклама|advertisement)\s*[.:·•|-]?\s*$",
    re.I | re.M,
)
_TG_LINK = re.compile(
    r"(?:https?://)?(?:www\.)?(?:t|telegram)\.(?:me|dog)/(\+[\w-]{6,}|joinchat/[\w-]{6,}|[a-z][a-z0-9_]{3,31})"
    r"|tg://resolve\?domain=([a-z][a-z0-9_]{3,31})|tg://join\?invite=([\w-]{6,})",
    re.I,
)
_WEB_LINK = re.compile(r"(?:https?://|www\.)[^\s<>\"')]+|\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,10}/[^\s<>\"')]*", re.I)
_MENTION = re.compile(r"(?<![\w@/])@([a-z][a-z0-9_]{3,31})", re.I)
_INVISIBLE = dict.fromkeys(map(ord, "​‌‍⁠﻿­"), None)
_TG_HOSTS = {"t.me", "telegram.me", "telegram.dog", "www.t.me"}
# Пути t.me, которые не имя чата.
_TG_SERVICE = {"share", "addstickers", "addemoji", "proxy", "socks", "iv", "setlanguage", "addtheme", "login",
               "confirmphone", "c", "boost", "giftcode", "invoice", "contact"}


@dataclass(frozen=True)
class AdVerdict:
    reason: str
    targets: tuple[str, ...] = ()  # чужие Telegram-цели — запоминаются для обучения


@dataclass
class Links:
    """Что есть в сообщении: чужие Telegram-цели («name» или «+invite») и сайты (домены)."""
    telegram: list[str] = field(default_factory=list)
    sites: list[str] = field(default_factory=list)


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).translate(_INVISIBLE).lower()
    return text.replace("ё", "е")


# Латиница и цифры, похожие на кириллицу: «кaзинo», «к@зин0».
_LOOKALIKE = str.maketrans({"a": "а", "c": "с", "e": "е", "h": "н", "k": "к", "m": "м", "o": "о", "p": "р",
                            "t": "т", "x": "х", "y": "у", "b": "в", "3": "з", "0": "о", "@": "а", "6": "б"})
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
        return token.translate(_LOOKALIKE) if _CYR.search(token) and _MIXED.search(token) else token
    return _TOKEN.sub(fix, norm)


def ad_words(text: str) -> list[str]:
    """Найденные рекламные слова целиком («подпишись», «казино»), без повторов.
    Ищутся и в тексте как есть, и без маскировки."""
    found: list[str] = []
    for norm in dict.fromkeys((normalize(text), deobfuscate(text))):
        for rx in _KEYWORDS_RE:
            m = rx.search(norm)
            if m and m.group(0) not in found:
                found.append(m.group(0))
    return found


def has_marker(text: str) -> bool:
    return bool(_MARKER.search(normalize(text)))


def is_bot_message(message: Message, own_bot_id: int) -> bool:
    """Сообщение от другого бота или отправленное через inline-бота."""
    if message.sender_chat is not None:  # анонимный админ, пост канала — это люди
        return False
    user = message.from_user
    if user is not None and user.is_bot and user.id != own_bot_id:
        return True
    via = message.via_bot
    return via is not None and via.id != own_bot_id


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
