"""Поиск по справке в любом чате: @бот <запрос>."""

from __future__ import annotations

from urllib.parse import quote

from aiogram import Router
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InlineQuery,
    InlineQueryResultArticle,
    InputTextMessageContent,
    LinkPreviewOptions,
)

from .. import emoji as ce
from .. import help_docs, texts
from ..context import AppContext
from ..rich import esc
from ..services.telegraph import anchor

router = Router(name="inline")


def _article(section: help_docs.Section, guide_url: str | None) -> InlineQueryResultArticle:
    body = "\n".join(f"• {item}" for item in section.items)
    text = f"<b>{esc(section.title)}</b>\n<i>{esc(section.summary)}</i>\n\n{body}"
    markup = None
    if guide_url:
        markup = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text=texts.INLINE_DETAILS_BUTTON,
                        url=f"{guide_url}#{quote(anchor(section.title))}",
                        icon_custom_emoji_id=ce.LIST.id,
                    )
                ]
            ]
        )
    return InlineQueryResultArticle(
        id=section.key,
        title=section.title,
        description=section.summary,
        input_message_content=InputTextMessageContent(
            message_text=text, parse_mode="HTML", link_preview_options=LinkPreviewOptions(is_disabled=True)
        ),
        reply_markup=markup,
    )


@router.inline_query()
async def inline_help(query: InlineQuery, app: AppContext) -> None:
    text = query.query.strip()
    sections = help_docs.search(text, limit=10) if text else list(help_docs.SECTIONS)
    await query.answer(
        [_article(s, app.help_url) for s in sections[:20]],
        cache_time=300,
        is_personal=False,
    )
