"""Добавление обязательного ресурса с проверкой реальных возможностей бота."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.types import Message, MessageOriginChannel, MessageOriginChat

from .. import texts
from ..telegram_gateway import ChatUnavailable, Gateway

log = logging.getLogger(__name__)

_USERNAME = re.compile(r"^(?:@|(?:https?://)?(?:t|telegram)\.me/)([A-Za-z][A-Za-z0-9_]{3,31})/?$")
_INVITE = re.compile(r"(?:t|telegram)\.me/(?:\+|joinchat/)", re.IGNORECASE)


class ResourceError(Exception):
    """Текст ошибки показывается администратору как есть."""


@dataclass
class ResolvedResource:
    chat_id: int
    kind: str  # channel | group
    title: str
    url: str


def parse_identifier(message: Message) -> int | str:
    origin = message.forward_origin
    if isinstance(origin, MessageOriginChannel):
        return origin.chat.id
    if isinstance(origin, MessageOriginChat):
        return origin.sender_chat.id
    text = (message.text or "").strip()
    if not text:
        raise ResourceError(texts.RES_ASK_IDENTIFIER)
    if _INVITE.search(text):
        raise ResourceError(texts.RES_INVITE_LINK)
    m = _USERNAME.match(text)
    if m:
        return "@" + m.group(1)
    if re.fullmatch(r"-?\d{5,20}", text):
        return int(text)
    raise ResourceError(texts.RES_BAD_FORMAT)


async def resolve(bot: Bot, gw: Gateway, ident: int | str, group_id: int, admin_id: int) -> ResolvedResource:
    try:
        chat = await bot.get_chat(ident)
    except (TelegramBadRequest, TelegramForbiddenError):
        raise ResourceError(texts.RES_CHAT_NOT_VISIBLE)
    if chat.type == "private":
        raise ResourceError(texts.RES_PRIVATE_CHAT)
    if chat.id == group_id:
        raise ResourceError(texts.RES_SAME_GROUP)
    kind = "channel" if chat.type == "channel" else "group"

    try:
        me = await gw.get_member(chat.id, gw.bot_id)
    except ChatUnavailable:
        me = None
    if kind == "channel" and (me is None or not me.is_admin):
        raise ResourceError(texts.RES_NEED_CHANNEL_ADMIN)
    if kind == "group" and (me is None or not me.is_member):
        raise ResourceError(texts.RES_NEED_GROUP_MEMBER)

    # Проверяем, что getChatMember по пользователям действительно работает.
    try:
        await gw.get_member(chat.id, admin_id)
    except ChatUnavailable as e:
        raise ResourceError(f"{texts.RES_CANNOT_CHECK}{e}")

    url = await _invite_url(bot, chat, me.can_invite_users if me else False)
    if not url:
        raise ResourceError(texts.RES_NO_INVITE_RIGHTS)
    return ResolvedResource(chat_id=chat.id, kind=kind, title=chat.title or str(chat.id), url=url)


async def _invite_url(bot: Bot, chat, can_invite: bool) -> str | None:
    if chat.username:
        return f"https://t.me/{chat.username}"
    if getattr(chat, "invite_link", None):
        return chat.invite_link
    if not can_invite:
        return None
    try:
        link = await bot.create_chat_invite_link(chat.id, name=texts.RES_INVITE_NAME)
        return link.invite_link
    except (TelegramBadRequest, TelegramForbiddenError) as e:
        log.warning("createChatInviteLink %s: %s", chat.id, e.message)
        return None
