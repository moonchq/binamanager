"""Сообщения в группах: команды администраторов и проверка всех остальных сообщений."""

from __future__ import annotations

import asyncio
import io
import logging

from aiogram import F, Router
from aiogram.enums import ContentType as CT
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, Filter
from aiogram.types import Message, ReplyParameters

from .. import keyboards, texts
from ..context import AppContext
from ..services.content import mask_mat, media_info, media_thumbnail, message_text
from ..services.guard import Incoming, Verdict
from ..services.permissions import missing_group_rights
from .common import ask_owner_to_connect, can_configure, connect_group, is_group_owner, owns_group, render_status

log = logging.getLogger(__name__)
router = Router(name="group")
router.message.filter(F.chat.type.in_({"group", "supergroup"}))

# Пользовательский контент, который проверяем. Служебные сообщения
# (вход/выход, закрепы, смена названия) не трогаем.
CHECKED = {
    CT.TEXT,
    CT.ANIMATION,
    CT.AUDIO,
    CT.DOCUMENT,
    CT.LIVE_PHOTO,
    CT.PAID_MEDIA,
    CT.PHOTO,
    CT.STICKER,
    CT.STORY,
    CT.VIDEO,
    CT.VIDEO_NOTE,
    CT.VOICE,
    CT.CHECKLIST,
    CT.CONTACT,
    CT.DICE,
    CT.GAME,
    CT.POLL,
    CT.VENUE,
    CT.LOCATION,
    CT.RICH_MESSAGE,
    CT.INVOICE,
}


class GroupAdmin(Filter):
    """Отправитель — администратор этой группы (проверка без кэша)."""

    async def __call__(self, message: Message, app: AppContext) -> bool:
        if message.from_user is None or message.sender_chat is not None:
            return False
        return await app.perms.is_admin(message.chat.id, message.from_user.id, fresh=True)


class Allowed(Filter):
    """Ранг отправителя позволяет действие в этой группе (с учётом «доступ»)."""

    def __init__(self, action: str) -> None:
        self.action = action

    async def __call__(self, message: Message, app: AppContext) -> bool:
        if message.from_user is None or message.sender_chat is not None:
            return False
        return await app.ranks.allowed(message.chat.id, message.from_user.id, self.action)


VOICE_TYPES = {CT.VOICE, CT.VIDEO_NOTE}
_voice_tasks: set[asyncio.Task] = set()  # ссылки на фоновые расшифровки, чтобы их не собрал GC


def _user_name(message: Message) -> str:
    u = message.from_user
    return (u.full_name if u else "") or (f"@{u.username}" if u and u.username else texts.USER_FALLBACK)


@router.message(
    Command("setup", "status", "help"), lambda m: m.sender_chat is not None and m.sender_chat.id == m.chat.id
)
async def anonymous_admin(message: Message, app: AppContext) -> None:
    await app.gw.send_message(message.chat.id, texts.ANONYMOUS_ADMIN)


@router.message(Command("setup"), GroupAdmin())
async def group_setup(message: Message, app: AppContext) -> None:
    if message.from_user is None:
        return
    user_id = message.from_user.id
    if await app.repo.get_group(message.chat.id) is None and not await is_group_owner(app, message.chat.id, user_id):
        await ask_owner_to_connect(app, message.chat.id)
        return
    group = await connect_group(
        app, message.chat.id, message.chat.title or str(message.chat.id), user_id, message.from_user.full_name
    )
    rights = await app.perms.bot_rights(group.chat_id)
    need = missing_group_rights(rights)
    if await app.repo.has_started(user_id) and await can_configure(app, group.chat_id, user_id):
        resources = await app.repo.list_resources(group.chat_id)
        await app.gw.send_message(user_id, texts.panel(group, resources, rights), keyboards.panel(group))
    await app.gw.send_message(group.chat_id, texts.setup_done(group, need), keyboards.open_settings(app.bot_username))
    log.info("Группа %s подключена администратором %s", group.chat_id, user_id)


@router.message(Command("status"), Allowed("status"))
async def group_status(message: Message, app: AppContext) -> None:
    group = await app.repo.get_group(message.chat.id)
    if group is None:
        await ask_owner_to_connect(app, message.chat.id)
        return
    await app.gw.send_message(
        message.chat.id, await render_status(app, group), keyboards.open_settings(app.bot_username)
    )


@router.message(Command("help"))
async def group_help(message: Message, app: AppContext) -> None:
    """Справка видна всем и остаётся в чате."""
    if message.from_user and not message.sender_chat and len((message.text or "").split()) > 1:
        from .private import help_search

        await help_search(message, app)
        return
    if message.from_user is None or message.sender_chat is not None:
        return
    await app.gw.send_message(message.chat.id, texts.help_group(app.help_bot_username, app.help_url))


@router.message()
async def group_message(message: Message, app: AppContext) -> None:
    if message.migrate_to_chat_id:
        # Группа стала супергруппой — переносим настройки на новый ID.
        await app.repo.migrate_group(message.chat.id, message.migrate_to_chat_id)
        log.info("Миграция группы %s → %s", message.chat.id, message.migrate_to_chat_id)
        return
    group = await app.repo.get_group(message.chat.id)
    if not owns_group(app, group):
        return
    # Анонимные админы, посты привязанного канала и сообщения от имени
    # каналов приходят с sender_chat — пользователя для проверки там нет.
    if message.sender_chat is not None or message.from_user is None or message.from_user.is_bot:
        return
    # Для команд вида «мут @username»: Telegram не ищет людей по username.
    await app.repo.remember_username(message.from_user.username, message.from_user.id)
    await app.repo.note_member(
        message.chat.id,
        message.from_user.id,
        _user_name(message),
        username=message.from_user.username,
        is_bot=message.from_user.is_bot,
        wrote=True,
    )
    await app.repo.note_activity(message.chat.id, message.from_user.id)
    if message.content_type not in CHECKED:
        return
    media = media_info(message)
    thumb = media_thumbnail(message)
    verdict = await app.guard.handle(
        Incoming(
            group_id=message.chat.id,
            group_title=message.chat.title or "",
            user_id=message.from_user.id,
            user_name=_user_name(message),
            message_id=message.message_id,
            media_group_id=message.media_group_id,
            text=message_text(message),
            sticker_set=message.sticker.set_name if message.sticker else None,
            file_id=media[0] if media else None,
            file_unique_id=media[1] if media else None,
            media_kind=media[2] if media else None,
            media_mime=media[3] if media else "image/jpeg",
            media_duration=media[4] if media else None,
            thumb_file_id=thumb[0] if thumb else None,
            thumb_unique_id=thumb[1] if thumb else None,
        )
    )
    if message.content_type in VOICE_TYPES and verdict in (Verdict.OK, Verdict.EXEMPT) and app.speech is not None:
        group = await app.repo.get_group(message.chat.id)
        if group is not None and group.voice_text_enabled and len(_voice_tasks) < 32:
            task = asyncio.create_task(_transcribe(app, message, group.mat_enabled))
            _voice_tasks.add(task)
            task.add_done_callback(_voice_tasks.discard)


async def _transcribe(app: AppContext, message: Message, hide_mat: bool) -> None:
    """Скачать голосовое (или кружок), отдать в сервис распознавания, ответить текстом.
    Работает в фоне: обработка остальных сообщений не ждёт."""
    if app.speech is None or message.bot is None:
        return
    media = message.voice or message.video_note
    if media is None or not app.speech.fits(media.duration) or app.speech.busy():
        return
    try:
        buf = io.BytesIO()
        await message.bot.download(media, destination=buf)
        name = "voice.ogg" if message.voice else "circle.mp4"
        text = await app.speech.transcribe(buf.getvalue(), name)
        if not text:
            return
        if hide_mat:
            text = mask_mat(text)
        await message.bot.send_message(
            message.chat.id,
            texts.voice_text(text[:3500]),
            parse_mode="HTML",
            reply_parameters=ReplyParameters(message_id=message.message_id, allow_sending_without_reply=False),
        )
    except (
        TelegramAPIError,
        OSError,
        RuntimeError,
        ValueError,
    ) as e:  # сеть, удалённое сообщение — расшифровка просто не появится
        log.info("Расшифровка в %s не отправлена: %s", message.chat.id, type(e).__name__)
