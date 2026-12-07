"""Группа: команды модерации (мут, бан, кик…) и чистка рекламы ботов."""

from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.filters import Filter
from aiogram.types import Message, User

from .. import texts
from ..context import AppContext
from ..rich import mention
from ..services import ads
from ..services.moderation import NEEDS_RIGHT, PUNISHING, ModCommand, clamp_duration, format_duration, parse

log = logging.getLogger(__name__)
router = Router(name="moderation")
router.message.filter(F.chat.type.in_({"group", "supergroup"}))
router.edited_message.filter(F.chat.type.in_({"group", "supergroup"}))

DEFAULT_MUTE_MINUTES = 30


# ---------- чистка рекламы ботов ----------
async def remove_bot_ad(app: AppContext, message: Message) -> bool:
    """True — сообщение бота оказалось рекламой и удалено."""
    if not ads.is_bot_message(message, app.gw.bot_id):
        return False
    group = await app.repo.get_group(message.chat.id)
    if group is None or not group.ads_enabled:
        return False
    sender = message.from_user
    author = sender if sender is not None and sender.is_bot else message.via_bot
    # Доверенные боты и боты-администраторы группы не проверяются. Если реклама
    # отправлена человеком через inline-бота, а этот человек админ/доверенный — тоже.
    for uid in {author.id, sender.id if sender else author.id}:
        if await app.repo.is_trusted(group.chat_id, uid) or await app.perms.is_admin(group.chat_id, uid):
            return False
    verdict = ads.detect(message)
    if verdict is None:
        return False
    if await app.gw.delete_message(message.chat.id, message.message_id):
        await app.repo.add_punishment(group.chat_id, author.id, "ad", verdict.reason)
        log.info("Реклама бота @%s удалена в %s: %s", author.username, group.chat_id, verdict.reason)
    return True


@router.edited_message()
async def edited_bot_message(message: Message, app: AppContext) -> None:
    """Бот может дописать рекламу в уже отправленное сообщение."""
    await remove_bot_ad(app, message)


# ---------- команды модерации ----------
class ModCommandFilter(Filter):
    async def __call__(self, message: Message, app: AppContext) -> bool | dict:
        if message.from_user is None or message.from_user.is_bot:
            return False
        cmd = parse(message.text, app.bot_username)
        return {"cmd": cmd} if cmd else False


async def _tell(app: AppContext, message: Message, text: str) -> None:
    """Ответ видит только автор команды (эфемерное сообщение исчезает само);
    если Telegram не поддержит — обычное сообщение, удаляемое через 10 с."""
    if message.from_user and await app.gw.send_ephemeral(message.chat.id, message.from_user.id, text):
        return
    await app.tidy.transient(message.chat.id, text, delay=10)


def _name(user: User) -> str:
    return user.full_name or (f"@{user.username}" if user.username else str(user.id))


async def _resolve_target(app: AppContext, message: Message, cmd: ModCommand) -> tuple[int, str] | str | None:
    """(id, имя) цели, текст ошибки или None — цель не указана."""
    reply = _real_reply(message)
    if cmd.user_id:
        return cmd.user_id, f"ID {cmd.user_id}"
    if cmd.username:
        uid = await app.repo.user_by_username(cmd.username)
        return (uid, f"@{cmd.username}") if uid else texts.MOD_UNKNOWN_USER
    for e in message.entities or []:
        if e.type == "text_mention" and e.user:
            return e.user.id, _name(e.user)
    if reply is not None and reply.from_user is not None and reply.sender_chat is None:
        return reply.from_user.id, _name(reply.from_user)
    return None


def _real_reply(message: Message) -> Message | None:
    """В темах форума Telegram подставляет «ответ» на служебное сообщение
    о создании темы — это не ответ человеку."""
    reply = message.reply_to_message
    if reply is None or reply.forum_topic_created is not None:
        return None
    return reply


async def _actor_allowed(app: AppContext, chat_id: int, user_id: int, right: str | None) -> str | None:
    if app.perms.is_owner(user_id):
        return None
    info = await app.gw.get_member(chat_id, user_id)
    if not info.is_admin:
        return texts.MOD_NOT_ADMIN
    if right == "restrict" and not info.can_restrict_members:
        return texts.MOD_NO_RIGHT["restrict"]
    if right == "delete" and not info.can_delete_messages:
        return texts.MOD_NO_RIGHT["delete"]
    return None


async def _bot_allowed(app: AppContext, chat_id: int, right: str | None) -> str | None:
    info = await app.perms.bot_rights(chat_id)
    if right == "restrict" and not (info and info.can_restrict_members):
        return texts.mod_bot_rights("«Блокировка участников»")
    if right == "delete" and not (info and info.can_delete_messages):
        return texts.mod_bot_rights("«Удаление сообщений»")
    return None


@router.message(ModCommandFilter())
async def moderation(message: Message, app: AppContext, cmd: ModCommand) -> None:
    chat_id = message.chat.id
    if message.sender_chat is not None:
        if message.sender_chat.id == chat_id and cmd.explicit:
            await app.tidy.transient(chat_id, texts.ANONYMOUS_ADMIN, delay=15)
            return
        raise SkipHandler()
    actor = message.from_user.id
    # Не администратор — это обычное сообщение, его проверит защита группы.
    if not await app.perms.is_admin(chat_id, actor, fresh=True):
        raise SkipHandler()

    right = NEEDS_RIGHT[cmd.action]
    if cmd.action == "del":
        reply = _real_reply(message)
        if reply is None:
            if cmd.explicit:
                await _tell(app, message, texts.MOD_NO_REPLY)
                return
            raise SkipHandler()
        problem = await _actor_allowed(app, chat_id, actor, right) or await _bot_allowed(app, chat_id, right)
        if problem:
            await _tell(app, message, problem)
            return
        await app.gw.delete_message(chat_id, reply.message_id)
        await app.gw.delete_message(chat_id, message.message_id)
        return

    target = await _resolve_target(app, message, cmd)
    if target is None:
        if cmd.explicit:
            await _tell(app, message, texts.MOD_NO_TARGET)
            return
        raise SkipHandler()  # «мут» без адресата — просто слово в разговоре
    if isinstance(target, str):
        await _tell(app, message, target)
        return
    target_id, target_name = target

    problem = await _actor_allowed(app, chat_id, actor, right) or await _bot_allowed(app, chat_id, right)
    if problem:
        await _tell(app, message, problem)
        return
    if cmd.action in PUNISHING:
        protected = target_id == app.gw.bot_id or app.perms.is_owner(target_id)
        if not protected:
            protected = (await app.gw.get_member(chat_id, target_id)).is_admin
        if protected:
            await _tell(app, message, texts.MOD_PROTECTED)
            return

    who = mention(target_id, target_name)
    group = await app.repo.get_group(chat_id)
    now = app.repo.now()
    duration = ""
    ok = True
    if cmd.action == "mute":
        default = (group.mute_minutes if group else DEFAULT_MUTE_MINUTES) * 60
        seconds = clamp_duration(cmd.duration if cmd.duration is not None else default)
        ok = await app.gw.restrict(chat_id, target_id, now + seconds if seconds else 0)
        duration = format_duration(seconds)
        if ok:
            await app.repo.add_punishment(chat_id, target_id, "mod_mute", cmd.reason, seconds or None)
    elif cmd.action == "unmute":
        ok = await app.gw.unrestrict(chat_id, target_id)
        if ok:
            app.flood.reset(chat_id, target_id)
            await app.repo.set_flood_state(chat_id, target_id, "normal")
    elif cmd.action == "ban":
        seconds = clamp_duration(cmd.duration if cmd.duration is not None else 0)
        ok = await app.gw.ban(chat_id, target_id, now + seconds if seconds else 0)
        duration = format_duration(seconds)
        if ok:
            await app.repo.add_punishment(chat_id, target_id, "mod_ban", cmd.reason, seconds or None)
    elif cmd.action == "unban":
        ok = await app.gw.unban(chat_id, target_id)
    elif cmd.action == "kick":
        ok = await app.gw.ban(chat_id, target_id) and await app.gw.unban(chat_id, target_id)
        if ok:
            await app.repo.add_punishment(chat_id, target_id, "mod_kick", cmd.reason)
    elif cmd.action == "trust":
        await app.repo.add_trusted(chat_id, target_id, actor)
    elif cmd.action == "untrust":
        await app.repo.remove_trusted(chat_id, target_id)

    if not ok:
        await _tell(app, message, texts.MOD_FAILED)
        return
    log.info("Модерация %s: %s -> %s в %s", cmd.action, actor, target_id, chat_id)
    await app.gw.send_message(chat_id, texts.mod_done(cmd.action, who, duration, cmd.reason))

