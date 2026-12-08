"""Распознавание рекламы в сообщениях других ботов.

Проверяются только сообщения ботов: отправленные самим ботом или
пользователем через inline-бота («via @bot»). Сообщения людей не трогаем — в том
числе анонимных админов и постов от имени канала (Telegram подписывает их
служебными ботами @GroupAnonymousBot и @Channel_Bot).

Сообщение считается рекламой, если в нём (в тексте или на кнопках) есть рекламное
слово И куда-то зовут: ссылка, кнопка-ссылка или @упоминание. Или сразу три
рекламных слова. Одна ссылка или кнопка — не реклама: так выглядят игры,
музыка, видео и другие обычные боты.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from aiogram.types import InlineKeyboardMarkup, Message

# Корни рекламных слов (после нормализации: нижний регистр, ё -> е).
KEYWORDS: tuple[str, ...] = (
    "реклам", "#ad", "#промо", "спонсор", "партнер", "промокод", "скидк", "акци", "распродаж",
    "бесплатн", "заработ", "доход", "пассивн", "казино", "ставк", "букмекер", "бонус", "розыгрыш",
    "подпишис", "подписывайс", "подписат", "переходи", "переходит", "успей",
    "только сегодня", "лучший канал", "наш канал", "в нашем канале", "крипт", "airdrop", "usdt",
    "инвест", "трейд", "giveaway", "promo", "sponsor", "sale", "discount", "earn", "free", "casino",
    "subscribe", "join now",
)

_LINK = re.compile(
    r"(https?://|www\.|\bt\.me/|\btelegram\.(me|dog)/|\btg://|\bjoinchat/|(?<![\w@])\+[a-z0-9_-]{10,})",
    re.I,
)
# Корень ищем только с начала слова: «акци» не должно находиться в «реакция».
_KEYWORDS_RE = [re.compile(r"(?<![\w#])" + re.escape(k)) for k in KEYWORDS]
_MENTION = re.compile(r"(?<![\w@])@[a-z][a-z0-9_]{3,}", re.I)
_INVISIBLE = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff\u00ad"), None)


@dataclass(frozen=True)
class AdVerdict:
    reason: str


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).translate(_INVISIBLE).lower()
    return text.replace("ё", "е")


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


def detect(message: Message) -> AdVerdict | None:
    buttons = _buttons(message.reply_markup)
    text = message.text or message.caption or ""
    entities = message.entities or message.caption_entities or []
    # Призыв часто только на кнопке: «Подписаться», «Забрать бонус».
    words = sum(1 for k in _KEYWORDS_RE if k.search(normalize(" ".join([text, *(b.text for b in buttons)]))))
    if not words:
        return None
    if any(b.url or b.login_url or b.web_app for b in buttons):
        return AdVerdict("кнопка-ссылка и рекламные слова")
    if any(e.type in ("url", "text_link") for e in entities) or _LINK.search(text):
        return AdVerdict("ссылка и рекламные слова")
    if any(e.type == "mention" for e in entities) or _MENTION.search(text):
        return AdVerdict("упоминание и рекламные слова")
    if words >= 3:
        return AdVerdict("рекламные слова")
    return None
