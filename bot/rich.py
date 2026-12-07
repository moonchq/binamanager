"""Отправка rich-сообщений (sendRichMessage, Bot API 10.5+).

Весь текст бота пишется в Rich HTML (заголовки, списки, таблицы, цитаты,
футер). Если Telegram отклонит rich-сообщение, отправляем то же содержимое
обычным HTML-сообщением — пользователь не останется без ответа."""

from __future__ import annotations

import html as _html
import logging
import re

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import InlineKeyboardMarkup, InputRichMessage, Message

log = logging.getLogger(__name__)


def esc(value: object) -> str:
    return _html.escape(str(value), quote=True)


def mention(user_id: int, name: str) -> str:
    return f'<a href="tg://user?id={int(user_id)}">{esc(name or "пользователь")}</a>'


def rich(html_text: str) -> InputRichMessage:
    return InputRichMessage(html=html_text, skip_entity_detection=True)


async def send_rich(
    bot: Bot, chat_id: int, html_text: str, keyboard: InlineKeyboardMarkup | None = None
) -> Message:
    try:
        return await bot.send_rich_message(chat_id=chat_id, rich_message=rich(html_text), reply_markup=keyboard)
    except TelegramBadRequest as e:
        if _is_chat_error(e):
            raise
        log.warning("sendRichMessage отклонён (%s), отправляю обычным HTML", e.message)
        return await bot.send_message(
            chat_id, to_legacy_html(html_text), reply_markup=keyboard, parse_mode="HTML",
            disable_web_page_preview=True,
        )


async def edit_rich(
    bot: Bot, chat_id: int, message_id: int, html_text: str, keyboard: InlineKeyboardMarkup | None = None
) -> None:
    try:
        await bot.edit_message_text(
            chat_id=chat_id, message_id=message_id, rich_message=rich(html_text), reply_markup=keyboard
        )
    except TelegramBadRequest as e:
        if "message is not modified" in e.message.lower() or _is_chat_error(e):
            raise
        log.warning("editMessageText(rich) отклонён (%s), правлю обычным HTML", e.message)
        await bot.edit_message_text(
            text=to_legacy_html(html_text), chat_id=chat_id, message_id=message_id,
            reply_markup=keyboard, parse_mode="HTML", disable_web_page_preview=True,
        )


def _is_chat_error(e: TelegramBadRequest) -> bool:
    msg = e.message.lower()
    return any(s in msg for s in ("chat not found", "message to edit not found", "message can't be edited"))


# --- запасной вариант: Rich HTML -> обычный Telegram HTML ---
_RULES: list[tuple[str, str]] = [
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


def to_legacy_html(text: str) -> str:
    out = text
    for pattern, repl in _RULES:
        out = re.sub(pattern, repl, out, flags=re.S | re.I)
    return re.sub(r"\n{3,}", "\n\n", out).strip()
