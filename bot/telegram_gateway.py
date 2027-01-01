"""Тонкая обёртка над Bot API: единая обработка ошибок Telegram,
чтобы сервисы не зависели от aiogram-исключений и легко тестировались."""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol

from aiogram import Bot
from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramMigrateToChat,
    TelegramNetworkError,
    TelegramRetryAfter,
)
from aiogram.methods import AnswerPreCheckoutQuery, BanChatMember, RestrictChatMember
from aiogram.types import (
    ChatPermissions,
    EphemeralMessageParameters,
    ForceReply,
    InlineKeyboardMarkup,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
)

from .rich import edit_html, send_html

Markup = InlineKeyboardMarkup | ReplyKeyboardMarkup | ReplyKeyboardRemove | ForceReply

log = logging.getLogger(__name__)

MEMBER_STATUSES = {"creator", "administrator", "member"}
ADMIN_STATUSES = {"creator", "administrator"}

# Тексты ошибок getChatMember, которые означают «такого участника нет».
_NOT_A_MEMBER_ERRORS = ("user not found", "participant_id_invalid", "user_not_participant")


@dataclass(frozen=True)
class MemberInfo:
    status: str
    is_member: bool
    is_admin: bool
    can_delete_messages: bool = False
    can_restrict_members: bool = False
    can_invite_users: bool = False


@dataclass(frozen=True)
class AdminInfo:
    user_id: int
    name: str
    is_bot: bool
    status: str
    is_anonymous: bool = False
    username: str | None = None


class ChatUnavailable(Exception):
    """У бота нет доступа к чату (не админ канала, удалён из группы и т.п.)."""


class Gateway(Protocol):
    bot_id: int
    bot_username: str

    async def get_member(self, chat_id: int, user_id: int) -> MemberInfo: ...
    async def delete_message(self, chat_id: int, message_id: int) -> bool: ...
    async def send_message(self, chat_id: int, text: str, keyboard: Markup | None = None) -> int | None: ...
    async def restrict(self, chat_id: int, user_id: int, until: int) -> bool: ...
    async def edit_message(
        self, chat_id: int, message_id: int, text: str, keyboard: InlineKeyboardMarkup | None = None
    ) -> bool: ...
    async def unrestrict(self, chat_id: int, user_id: int) -> bool: ...
    async def ban(self, chat_id: int, user_id: int, until: int = 0) -> bool: ...
    async def unban(self, chat_id: int, user_id: int) -> bool: ...
    async def send_ephemeral(
        self, chat_id: int, user_id: int, text: str, keyboard: InlineKeyboardMarkup | None = None
    ) -> bool: ...
    async def list_admins(self, chat_id: int) -> list[AdminInfo]: ...
    async def create_invite(
        self, chat_id: int, name: str, expire: int | None, member_limit: int | None = 1
    ) -> str | None: ...
    async def leave_chat(self, chat_id: int) -> bool: ...
    async def migrated_to(self, chat_id: int) -> int | None: ...
    async def sticker_set_title(self, name: str) -> str | None: ...
    async def download_file(self, file_id: str) -> bytes | None: ...
    async def send_media(self, chat_id: int, kind: str, file_id: str, caption: str | None = None) -> int | None: ...
    async def get_member_count(self, chat_id: int) -> int | None: ...


# Все права участника: так Telegram снимает ограничения (мут) полностью,
# дальше действуют обычные права группы.
FULL_PERMISSIONS = ChatPermissions(
    can_send_messages=True,
    can_send_audios=True,
    can_send_documents=True,
    can_send_photos=True,
    can_send_videos=True,
    can_send_video_notes=True,
    can_send_voice_notes=True,
    can_send_polls=True,
    can_send_other_messages=True,
    can_add_web_page_previews=True,
    can_change_info=True,
    can_invite_users=True,
    can_pin_messages=True,
    can_manage_topics=True,
)


def member_info_from(member) -> MemberInfo:
    status = str(member.status.value if hasattr(member.status, "value") else member.status)
    is_member = status in MEMBER_STATUSES or (status == "restricted" and bool(getattr(member, "is_member", False)))
    is_admin = status in ADMIN_STATUSES
    creator = status == "creator"
    return MemberInfo(
        status=status,
        is_member=is_member,
        is_admin=is_admin,
        can_delete_messages=creator or bool(getattr(member, "can_delete_messages", False)),
        can_restrict_members=creator or bool(getattr(member, "can_restrict_members", False)),
        can_invite_users=creator or bool(getattr(member, "can_invite_users", False)),
    )


class AiogramGateway:
    def __init__(self, bot: Bot, bot_id: int, bot_username: str) -> None:
        self.bot = bot
        self.bot_id = bot_id
        self.bot_username = bot_username

    async def get_member(self, chat_id: int, user_id: int) -> MemberInfo:
        try:
            member = await self.bot.get_chat_member(chat_id, user_id)
        except TelegramBadRequest as e:
            msg = e.message.lower()
            if any(s in msg for s in _NOT_A_MEMBER_ERRORS):
                return MemberInfo(status="left", is_member=False, is_admin=False)
            raise ChatUnavailable(e.message) from e
        except TelegramForbiddenError as e:
            raise ChatUnavailable(e.message) from e
        return member_info_from(member)

    async def delete_message(self, chat_id: int, message_id: int) -> bool:
        try:
            return bool(await self.bot.delete_message(chat_id, message_id))
        except (TelegramBadRequest, TelegramForbiddenError) as e:
            log.warning("deleteMessage %s/%s: %s", chat_id, message_id, e.message)
            return False

    async def send_message(self, chat_id: int, text: str, keyboard: Markup | None = None) -> int | None:
        """Rich или обычный HTML — по разметке текста (см. rich.is_rich)."""
        try:
            msg = await send_html(self.bot, chat_id, text, keyboard)
            return msg.message_id
        except TelegramForbiddenError:
            # Пользователь заблокировал бота / бота выгнали из чата.
            log.info("send %s: forbidden", chat_id)
            return None
        except TelegramBadRequest as e:
            log.warning("send %s: %s", chat_id, e.message)
            return None

    async def restrict(self, chat_id: int, user_id: int, until: int) -> bool:
        try:
            return bool(
                await self.bot.restrict_chat_member(
                    chat_id,
                    user_id,
                    permissions=ChatPermissions(can_send_messages=False),
                    until_date=until,
                )
            )
        except (TelegramBadRequest, TelegramForbiddenError) as e:
            log.warning("restrictChatMember %s/%s: %s", chat_id, user_id, e.message)
            return False

    async def edit_message(
        self, chat_id: int, message_id: int, text: str, keyboard: InlineKeyboardMarkup | None = None
    ) -> bool:
        try:
            await edit_html(self.bot, chat_id, message_id, text, keyboard)
            return True
        except (TelegramBadRequest, TelegramForbiddenError) as e:
            log.debug("edit %s/%s: %s", chat_id, message_id, e.message)
            return False

    async def create_invite(
        self, chat_id: int, name: str, expire: int | None, member_limit: int | None = 1
    ) -> str | None:
        """Ссылка-приглашение (нужно право «Пригласительные ссылки»). По умолчанию
        одноразовая; expire=None и member_limit=None — постоянная, без лимита."""
        try:
            link = await self.bot.create_chat_invite_link(
                chat_id, name=name[:32], expire_date=expire, member_limit=member_limit
            )
            return link.invite_link
        except (TelegramBadRequest, TelegramForbiddenError) as e:
            log.warning("createChatInviteLink %s: %s", chat_id, e.message)
            return None

    async def leave_chat(self, chat_id: int) -> bool:
        try:
            return bool(await self.bot.leave_chat(chat_id))
        except (TelegramBadRequest, TelegramForbiddenError) as e:
            log.warning("leaveChat %s: %s", chat_id, e.message)
            return False

    async def migrated_to(self, chat_id: int) -> int | None:
        """Новый ID, если обычная группа стала супергруппой; иначе None."""
        try:
            await self.bot.get_chat(chat_id)
        except TelegramMigrateToChat as e:
            return e.migrate_to_chat_id
        except (TelegramBadRequest, TelegramForbiddenError):
            pass
        return None

    async def unrestrict(self, chat_id: int, user_id: int) -> bool:
        try:
            return bool(await self.bot.restrict_chat_member(chat_id, user_id, permissions=FULL_PERMISSIONS))
        except (TelegramBadRequest, TelegramForbiddenError) as e:
            log.warning("unrestrict %s/%s: %s", chat_id, user_id, e.message)
            return False

    async def ban(self, chat_id: int, user_id: int, until: int = 0) -> bool:
        try:
            return bool(await self.bot.ban_chat_member(chat_id, user_id, until_date=until or None))
        except (TelegramBadRequest, TelegramForbiddenError) as e:
            log.warning("banChatMember %s/%s: %s", chat_id, user_id, e.message)
            return False

    async def unban(self, chat_id: int, user_id: int) -> bool:
        try:
            return bool(await self.bot.unban_chat_member(chat_id, user_id, only_if_banned=True))
        except (TelegramBadRequest, TelegramForbiddenError) as e:
            log.warning("unbanChatMember %s/%s: %s", chat_id, user_id, e.message)
            return False

    async def send_media(self, chat_id: int, kind: str, file_id: str, caption: str | None = None) -> int | None:
        """Отправить одно медиа по file_id (фото, видео, gif, голосовое, аудио,
        документ, стикер, кружок). Для стикера и кружка подпись не передаётся:
        Bot API не поддерживает caption у этих типов."""
        method_name = f"send_{kind}"
        method = getattr(self.bot, method_name, None)
        if method is None:
            raise ChatUnavailable(f"Неизвестный тип медиа: {kind}")
        kwargs: dict = {"chat_id": chat_id, kind: file_id}
        if caption and kind not in ("sticker", "video_note"):
            kwargs["caption"] = caption
            kwargs["parse_mode"] = "HTML"
        try:
            msg = await method(**kwargs)
            return msg.message_id
        except TelegramForbiddenError:
            log.info("send_%s %s: forbidden", kind, chat_id)
            return None
        except TelegramBadRequest as e:
            log.warning("send_%s %s: %s", kind, chat_id, e.message)
            return None

    async def get_member_count(self, chat_id: int) -> int | None:
        """Сколько всего участников в группе (для честной оценки охвата базы)."""
        try:
            return int(await self.bot.get_chat_member_count(chat_id))
        except (TelegramBadRequest, TelegramForbiddenError) as e:
            log.debug("getChatMemberCount %s: %s", chat_id, e.message)
            return None

    async def send_ephemeral(
        self, chat_id: int, user_id: int, text: str, keyboard: InlineKeyboardMarkup | None = None
    ) -> bool:
        """Сообщение в группе, которое видит только user_id; исчезает само."""
        try:
            await self.bot.send_message(
                chat_id,
                text,
                parse_mode="HTML",
                disable_web_page_preview=True,
                reply_markup=keyboard,
                ephemeral_message_parameters=EphemeralMessageParameters(receiver_user_id=user_id),
            )
            return True
        except (TelegramBadRequest, TelegramForbiddenError) as e:
            log.info("ephemeral %s/%s: %s", chat_id, user_id, e.message)
            return False

    async def list_admins(self, chat_id: int) -> list[AdminInfo]:
        """Администраторы группы (для жалоб и списка состава). Пусто — нет доступа."""
        try:
            members = await self.bot.get_chat_administrators(chat_id)
        except (TelegramBadRequest, TelegramForbiddenError) as e:
            log.warning("getChatAdministrators %s: %s", chat_id, e.message)
            return []
        return [
            AdminInfo(
                user_id=m.user.id,
                name=m.user.full_name or m.user.username or str(m.user.id),
                is_bot=m.user.is_bot,
                status=str(m.status.value if hasattr(m.status, "value") else m.status),
                is_anonymous=bool(getattr(m, "is_anonymous", False)),
                username=m.user.username,
            )
            for m in members
        ]

    async def sticker_set_title(self, name: str) -> str | None:
        """Название набора стикеров (для анти-18+). None — набор не найден."""
        try:
            return (await self.bot.get_sticker_set(name)).title
        except (TelegramBadRequest, TelegramForbiddenError) as e:
            log.info("getStickerSet %s: %s", name, e.message)
            return None

    async def download_file(self, file_id: str) -> bytes | None:
        """Скачать файл для проверки 18+. None — больше лимита, файл удалён или ошибка."""
        try:
            stream = await self.bot.download(file_id)
            return stream.read() if stream is not None else None
        except Exception as e:  # noqa: BLE001 — проверка не должна ронять обработку сообщений
            log.info("download %s: %s", file_id, type(e).__name__)
            return None


class RateLimitMiddleware(BaseRequestMiddleware):
    """Ограничивает исходящие запросы (token bucket) и повторяет запрос
    не более одного раза при 429/сетевой ошибке. Бесконечных повторов нет."""

    MAX_RETRY_AFTER = 10  # дольше ждать не будем — отдаём ошибку вызывающему

    def __init__(self, rps: float = 25.0) -> None:
        self._rate = rps
        self._tokens = rps
        self._updated = time.monotonic()
        self._lock = asyncio.Lock()

    async def _acquire(self) -> None:
        async with self._lock:
            while True:
                now = time.monotonic()
                self._tokens = min(self._rate, self._tokens + (now - self._updated) * self._rate)
                self._updated = now
                if self._tokens >= 1:
                    self._tokens -= 1
                    return
                await asyncio.sleep((1 - self._tokens) / self._rate)

    @staticmethod
    def _check_deadline(method):
        # Bot API превращает слишком короткое ограничение в бессрочное.
        if not isinstance(method, (BanChatMember, RestrictChatMember)):
            return
        until = method.until_date
        if until is None or until == 0:
            return
        if isinstance(until, timedelta):
            remaining = until.total_seconds()
        else:
            deadline = until.timestamp() if isinstance(until, datetime) else until
            remaining = deadline - time.time()
        if not 35 <= remaining <= 366 * 86400:
            raise TelegramBadRequest(method=method, message="Срок ограничения вне безопасного диапазона")

    async def __call__(self, make_request, bot, method):
        if isinstance(method, AnswerPreCheckoutQuery):
            # Telegram даёт 10 секунд, не ждём очереди исходящих сообщений.
            return await make_request(bot, method)
        await self._acquire()
        self._check_deadline(method)
        try:
            return await make_request(bot, method)
        except TelegramRetryAfter as e:
            if e.retry_after > self.MAX_RETRY_AFTER:
                raise
            log.warning("429 на %s, повтор через %ss", type(method).__name__, e.retry_after)
            await asyncio.sleep(e.retry_after)
        except TelegramNetworkError as e:
            log.warning("Сетевая ошибка на %s: %s, повтор через 1с", type(method).__name__, type(e).__name__)
            await asyncio.sleep(1)
        await self._acquire()
        self._check_deadline(method)
        return await make_request(bot, method)
