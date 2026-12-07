"""Сообщения в группах: команды администраторов и проверка всех остальных сообщений."""

from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.enums import ContentType as CT
from aiogram.filters import Command, Filter
from aiogram.types import Message

from .. import keyboards, texts
from ..context import AppContext
from ..services.guard import Incoming
from ..services.permissions import missing_group_rights
from .common import render_status

log = logging.getLogger(__name__)
router = Router(name="group")
router.message.filter(F.chat.type.in_({"group", "supergroup"}))

# Пользовательский контент, который проверяем. Служебные сообщения
# (вход/выход, закрепы, смена названия) не трогаем.
CHECKED = {
    CT.TEXT, CT.ANIMATION, CT.AUDIO, CT.DOCUMENT, CT.LIVE_PHOTO, CT.PAID_MEDIA, CT.PHOTO,
    CT.STICKER, CT.STORY, CT.VIDEO, CT.VIDEO_NOTE, CT.VOICE, CT.CHECKLIST, CT.CONTACT,
    CT.DICE, CT.GAME, CT.POLL, CT.VENUE, CT.LOCATION, CT.RICH_MESSAGE, CT.INVOICE,
}


class GroupAdmin(Filter):
    """Отправитель — администратор этой группы (проверка без кэша)."""

    async def __call__(self, message: Message, app: AppContext) -> bool:
        if message.from_user is None or message.sender_chat is not None:
            return False
        return await app.perms.is_admin(message.chat.id, message.from_user.id, fresh=True)


def _user_name(message: Message) -> str:
    u = message.from_user
    return (u.full_name if u else "") or (f"@{u.username}" if u and u.username else "пользователь")


@router.message(Command("setup", "status", "help"), lambda m: m.sender_chat is not None and m.sender_chat.id == m.chat.id)
async def anonymous_admin(message: Message, app: AppContext) -> None:
    await app.gw.send_message(
        message.chat.id,
        "<p>Вы пишете анонимно от имени группы — бот не может проверить, что вы администратор.</p>"
        "<footer>Отключите «Анонимность» в своих правах администратора или выполните команду в личке с ботом.</footer>",
    )


@router.message(Command("setup"), GroupAdmin())
async def group_setup(message: Message, app: AppContext) -> None:
    group = await app.repo.register_group(message.chat.id, message.chat.title or str(message.chat.id))
    need = missing_group_rights(await app.perms.bot_rights(group.chat_id))
    user_id = message.from_user.id
    in_dm = False
    if await app.repo.has_started(user_id):
        resources = await app.repo.list_resources(group.chat_id)
        in_dm = await app.gw.send_message(user_id, texts.panel(group, resources), keyboards.panel(group)) is not None
    kb = None if in_dm else keyboards.start_link(app.bot_username, "setup", "⚙️ Открыть настройки")
    await app.gw.send_message(group.chat_id, texts.setup_done(group, need, in_dm), kb)
    log.info("Группа %s подключена администратором %s", group.chat_id, user_id)


@router.message(Command("status"), GroupAdmin())
async def group_status(message: Message, app: AppContext) -> None:
    group = await app.repo.get_group(message.chat.id)
    if group is None:
        await app.gw.send_message(message.chat.id, "<p>Группа не подключена. Напишите /setup.</p>")
        return
    await app.gw.send_message(message.chat.id, await render_status(app, group))


@router.message(Command("help"), GroupAdmin())
async def group_help(message: Message, app: AppContext) -> None:
    await app.gw.send_message(message.chat.id, texts.help_private())


@router.message()
async def group_message(message: Message, app: AppContext) -> None:
    if message.migrate_to_chat_id:
        # Группа стала супергруппой — переносим настройки на новый ID.
        await app.repo.migrate_group(message.chat.id, message.migrate_to_chat_id)
        log.info("Миграция группы %s → %s", message.chat.id, message.migrate_to_chat_id)
        return
    # Анонимные админы, посты привязанного канала и сообщения от имени
    # каналов приходят с sender_chat — пользователя для проверки там нет.
    if message.sender_chat is not None or message.from_user is None or message.from_user.is_bot:
        return
    if message.content_type not in CHECKED:
        return
    await app.guard.handle(
        Incoming(
            group_id=message.chat.id,
            group_title=message.chat.title or "",
            user_id=message.from_user.id,
            user_name=_user_name(message),
            message_id=message.message_id,
            media_group_id=message.media_group_id,
        )
    )
