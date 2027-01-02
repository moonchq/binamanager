"""Доступ к панели и временные полномочия, выданные создателем группы."""

from __future__ import annotations

from typing import TYPE_CHECKING

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.methods import PromoteChatMember
from aiogram.types import ChatMemberAdministrator, ChatMemberRestricted

if TYPE_CHECKING:
    from ..context import AppContext

ADMIN_FIELDS = tuple(name for name in PromoteChatMember.model_fields if name.startswith("can_"))
# Возможность выдавать админку другим нельзя безопасно отозвать вместе с исходным доступом.
REVOKABLE = frozenset(
    {"can_manage_chat", "can_delete_messages", "can_restrict_members", "can_pin_messages", "can_manage_topics"}
)


def is_panel_bot(app: AppContext, bot_id: int) -> bool:
    return bool(app.panel_bot_id and app.panel_bot_id == bot_id)


def is_panel_owner(app: AppContext, uid: int, bot_id: int) -> bool:
    return bool(app.panel_owner_id and uid == app.panel_owner_id and is_panel_bot(app, bot_id))


async def creator_id(app: AppContext, gid: int) -> int | None:
    try:
        return next(
            (row.user_id for row in await app.gw.list_admins(gid) if row.status == "creator" and not row.is_bot), None
        )
    except (TelegramAPIError, OSError):
        return None


async def allowed(app: AppContext, gid: int, uid: int, bot_id: int) -> int | None:
    if not is_panel_owner(app, uid, bot_id):
        return None
    creator = await creator_id(app, gid)
    if creator is None or creator == uid:
        return creator
    row = await app.repo.owner.access(gid)
    if (
        row
        and row.owner_id == uid
        and row.creator_id == creator
        and row.status == "active"
        and row.until > app.repo.now()
    ):
        return creator
    return None


async def issue_admin(app: AppContext, bot: Bot, gid: int, uid: int, creator: int) -> str:
    if uid == creator:
        return "Вы создатель группы."
    row = await app.repo.owner.access(gid)
    if not row or row.creator_id != creator or row.status != "active" or row.until <= app.repo.now():
        return "Доступ недоступен."
    own = await bot.get_chat_member(gid, bot.id)
    target = await bot.get_chat_member(gid, uid)
    if target.status in ("creator", "administrator"):
        return "У вас уже есть права Telegram."
    if target.status != "member" and not (isinstance(target, ChatMemberRestricted) and target.is_member):
        return "Сначала вступите в группу."
    if not isinstance(own, ChatMemberAdministrator) or not own.can_promote_members:
        return "У бота нет права назначать администраторов."
    rights = {key: key in REVOKABLE and bool(getattr(own, key, False)) for key in ADMIN_FIELDS}
    if not any(rights.values()):
        return "У бота нет подходящих прав."
    await app.repo.owner.mark_admin(gid, row.token, True)
    await app.repo.owner.audit(gid, uid, creator, "Запрошено назначение временным администратором")
    if await bot(PromoteChatMember(chat_id=gid, user_id=uid, **rights)):
        await app.repo.owner.audit(gid, uid, creator, "Выданы временные права Telegram")
        return "Временные права выданы."
    await app.repo.owner.mark_admin(gid, row.token, False)
    return "Telegram отклонил назначение."


async def cleanup_admins(app: AppContext, bot: Bot) -> None:
    for old in await app.repo.owner.expired_admins():
        async with app.repo.owner.lock(old.chat_id):
            row = await app.repo.owner.access(old.chat_id)
            if not row or not row.admin_issued or (row.status == "active" and row.until > app.repo.now()):
                continue
            try:
                status = await bot.get_chat_member(row.chat_id, row.owner_id)
                if isinstance(status, ChatMemberAdministrator):
                    if not status.can_be_edited:
                        continue
                    if not await bot(
                        PromoteChatMember(
                            chat_id=row.chat_id, user_id=row.owner_id, **dict.fromkeys(ADMIN_FIELDS, False)
                        )
                    ):
                        continue
                await app.repo.owner.mark_admin(row.chat_id, row.token, False)
                await app.repo.owner.audit(row.chat_id, bot.id, row.creator_id, "Временные права Telegram сняты")
            except (TelegramAPIError, OSError):
                continue
