"""Добавление обязательного ресурса с проверкой реальных возможностей бота."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.types import Message, MessageOriginChannel, MessageOriginChat

from ..telegram_gateway import ChatUnavailable, Gateway

log = logging.getLogger(__name__)

_USERNAME = re.compile(r"^(?:@|(?:https?://)?(?:t|telegram)\.me/)([A-Za-z][A-Za-z0-9_]{3,31})/?$")
_INVITE = re.compile(r"(?:t|telegram)\.me/(?:\+|joinchat/)", re.I)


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
        raise ResourceError("Пришлите @username, ссылку t.me/username, ID или пересланный пост.")
    if _INVITE.search(text):
        raise ResourceError(
            "По пригласительной ссылке Telegram не даёт боту узнать чат. "
            "Пришлите числовой ID чата или перешлите пост из канала."
        )
    m = _USERNAME.match(text)
    if m:
        return "@" + m.group(1)
    if re.fullmatch(r"-?\d{5,20}", text):
        return int(text)
    raise ResourceError("Не понял формат. Пример: @mychannel, t.me/mychannel или -1001234567890.")


async def resolve(bot: Bot, gw: Gateway, ident: int | str, group_id: int, admin_id: int) -> ResolvedResource:
    try:
        chat = await bot.get_chat(ident)
    except (TelegramBadRequest, TelegramForbiddenError):
        raise ResourceError(
            "Бот не видит этот чат. Добавьте бота в канал администратором (или в группу участником) и повторите."
        )
    if chat.type == "private":
        raise ResourceError("Это личный чат, а нужен канал или группа.")
    if chat.id == group_id:
        raise ResourceError("Нельзя сделать обязательной подписку на эту же группу.")
    kind = "channel" if chat.type == "channel" else "group"

    try:
        me = await gw.get_member(chat.id, gw.bot_id)
    except ChatUnavailable:
        me = None
    if kind == "channel" and (me is None or not me.is_admin):
        raise ResourceError(
            "Чтобы проверять подписчиков канала, бот должен быть его администратором "
            "(достаточно минимальных прав). Назначьте бота и повторите."
        )
    if kind == "group" and (me is None or not me.is_member):
        raise ResourceError("Бот должен состоять в этой группе, чтобы проверять участников. Добавьте его и повторите.")

    # Проверяем, что getChatMember по пользователям действительно работает.
    try:
        await gw.get_member(chat.id, admin_id)
    except ChatUnavailable as e:
        raise ResourceError(f"Telegram не даёт проверять участников этого чата: {e}")

    url = await _invite_url(bot, chat, me.can_invite_users if me else False)
    if not url:
        raise ResourceError(
            "У чата нет публичного @username, а создать ссылку-приглашение бот не может. "
            "Выдайте боту право «Пригласительные ссылки» или сделайте чат публичным."
        )
    return ResolvedResource(chat_id=chat.id, kind=kind, title=chat.title or str(chat.id), url=url)


async def _invite_url(bot: Bot, chat, can_invite: bool) -> str | None:
    if chat.username:
        return f"https://t.me/{chat.username}"
    if getattr(chat, "invite_link", None):
        return chat.invite_link
    if not can_invite:
        return None
    try:
        link = await bot.create_chat_invite_link(chat.id, name="Обязательная подписка")
        return link.invite_link
    except (TelegramBadRequest, TelegramForbiddenError) as e:
        log.warning("createChatInviteLink %s: %s", chat.id, e.message)
        return None
