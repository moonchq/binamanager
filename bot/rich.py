"""Отправка сообщений: rich (sendRichMessage, Bot API 10.5+) или обычный HTML.

Тип выбирается по разметке: если в тексте есть блочные rich-теги
(заголовки, списки, таблицы, футер, кнопки <tg-button>) — уходит
rich-сообщение, иначе обычное HTML-сообщение. Rich используется только
для «витринных» экранов, короткие ответы остаются обычными.

Если Telegram отклонит rich-сообщение, отправляем то же содержимое
обычным HTML, а кнопки <tg-button> превращаем в inline-клавиатуру."""

from __future__ import annotations

import html as _html
import logging
import re

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import (
    ForceReply,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputRichMessage,
    Message,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
)

log = logging.getLogger(__name__)

_RICH_TAGS = re.compile(r"<(?:h[1-6]|p|ul|ol|table|footer|hr|details|aside|tg-button)\b", re.IGNORECASE)


def esc(value: object) -> str:
    return _html.escape(str(value), quote=True)


def mention(user_id: int, name: str) -> str:
    return f'<a href="tg://user?id={int(user_id)}">{esc(name or "пользователь")}</a>'


def is_rich(text: str) -> bool:
    return bool(_RICH_TAGS.search(text))


def rich(html_text: str) -> InputRichMessage:
    return InputRichMessage(html=html_text, skip_entity_detection=True)


async def send_html(bot: Bot, chat_id: int, text: str, keyboard=None, *, thread_id: int | None = None) -> Message:
    if not is_rich(text):
        return await bot.send_message(
            chat_id,
            text,
            reply_markup=keyboard,
            parse_mode="HTML",
            disable_web_page_preview=True,
            message_thread_id=thread_id,
        )
    try:
        return await bot.send_rich_message(
            chat_id=chat_id,
            rich_message=rich(text),
            reply_markup=keyboard,
            message_thread_id=thread_id,
        )
    except TelegramBadRequest as e:
        if _is_chat_error(e):
            raise
        log.warning("sendRichMessage отклонён (%s), отправляю обычным HTML", e.message)
        plain, kb = to_legacy(text, keyboard)
        return await bot.send_message(
            chat_id,
            plain,
            reply_markup=kb,
            parse_mode="HTML",
            disable_web_page_preview=True,
            message_thread_id=thread_id,
        )


async def edit_html(bot: Bot, chat_id: int, message_id: int, text: str, keyboard=None) -> None:
    if not is_rich(text):
        await bot.edit_message_text(
            text=text,
            chat_id=chat_id,
            message_id=message_id,
            reply_markup=keyboard,
            parse_mode="HTML",
            disable_web_page_preview=True,
        )
        return
    try:
        await bot.edit_message_text(
            chat_id=chat_id, message_id=message_id, rich_message=rich(text), reply_markup=keyboard
        )
    except TelegramBadRequest as e:
        if "message is not modified" in e.message.lower() or _is_chat_error(e):
            raise
        log.warning("editMessageText(rich) отклонён (%s), правлю обычным HTML", e.message)
        plain, kb = to_legacy(text, keyboard)
        if kb is not None and not isinstance(kb, InlineKeyboardMarkup):
            raise
        await bot.edit_message_text(
            text=plain,
            chat_id=chat_id,
            message_id=message_id,
            reply_markup=kb,
            parse_mode="HTML",
            disable_web_page_preview=True,
        )


def _is_chat_error(e: TelegramBadRequest) -> bool:
    msg = e.message.lower()
    return any(s in msg for s in ("chat not found", "message to edit not found", "message can't be edited"))


# --- запасной вариант: Rich HTML -> обычный Telegram HTML ---
_BUTTON = re.compile(r"<tg-button(?![-\w])([^>]*)>(.*?)</tg-button>", re.DOTALL | re.IGNORECASE)
_ATTR_URL = re.compile(r'\burl="([^"]*)"', re.IGNORECASE)
_ATTR_STYLE = re.compile(r'\bstyle="([^"]*)"', re.IGNORECASE)
_EMOJI_ID = re.compile(r'<tg-emoji\s+emoji-id="(\d+)"', re.IGNORECASE)
_EMOJI_TAG = re.compile(r"<tg-emoji\b[^>]*>.*?</tg-emoji>", re.DOTALL | re.IGNORECASE)

_RULES: list[tuple[str, str]] = [
    (r"</?tg-button-row[^>]*>", ""),
    (r"<h[1-6][^>]*>(.*?)</h[1-6]>", r"<b>\1</b>\n"),
    (r"<p[^>]*>(.*?)</p>", r"\1\n"),
    (r"<footer[^>]*>(.*?)</footer>", r"\n<i>\1</i>"),
    (r"<li[^>]*>(.*?)</li>", r"• \1\n"),
    (r"</?(ul|ol)[^>]*>", ""),
    (r"<hr\s*/?>", "──────────\n"),
    (r"<br\s*/?>", "\n"),
    (r"<caption[^>]*>(.*?)</caption>", r"<b>\1</b>\n"),
    (r"<tr[^>]*>(.*?)</tr>", r"\1\n"),
    (r"<t[hd][^>]*>(.*?)</t[hd]>", r"\1  "),
    (r"</?table[^>]*>", ""),
    (r"<mark>(.*?)</mark>", r"<b>\1</b>"),
    (r"<cite>(.*?)</cite>", r"\n— \1"),
]


def to_legacy(
    text: str, keyboard=None
) -> tuple[str, InlineKeyboardMarkup | ReplyKeyboardMarkup | ReplyKeyboardRemove | ForceReply | None]:
    """Rich HTML -> (обычный HTML, клавиатура). Кнопки <tg-button type="url">
    становятся inline-кнопками (добавляются к уже имеющимся inline-кнопкам),
    а если у сообщения reply-клавиатура — ссылками в тексте."""
    as_buttons = keyboard is None or isinstance(keyboard, InlineKeyboardMarkup)
    buttons: list[InlineKeyboardButton] = []

    def take(m: re.Match) -> str:
        url = _ATTR_URL.search(m.group(1))
        label = re.sub(r"<[^>]+>", "", _EMOJI_TAG.sub("", m.group(2))).strip()
        if not url:
            return ""
        href = _html.unescape(url.group(1))
        if as_buttons:
            icon = _EMOJI_ID.search(m.group(2))
            style = _ATTR_STYLE.search(m.group(1))
            buttons.append(
                InlineKeyboardButton(
                    text=_html.unescape(label),
                    url=href,
                    icon_custom_emoji_id=icon.group(1) if icon else None,
                    style=style.group(1) if style and style.group(1) != "link" else None,
                )
            )
            return ""
        return f'\n<a href="{esc(href)}">{m.group(2).strip()}</a>'

    out = _BUTTON.sub(take, text)
    for pattern, repl in _RULES:
        out = re.sub(pattern, repl, out, flags=re.DOTALL | re.IGNORECASE)
    out = re.sub(r"\n{3,}", "\n\n", out).strip()
    if buttons:
        existing = keyboard.inline_keyboard if isinstance(keyboard, InlineKeyboardMarkup) else []
        keyboard = InlineKeyboardMarkup(inline_keyboard=[[b] for b in buttons] + list(existing))
    return out, keyboard
