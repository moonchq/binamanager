"""События изменения статуса участников (chat_member / my_chat_member).

Telegram присылает chat_member только для чатов, где бот администратор, и
только если chat_member указан в allowed_updates (бот делает это сам).
Если события нет — подписка всё равно перепроверяется при следующем сообщении."""

from __future__ import annotations

import logging

from aiogram import Router
from aiogram.types import ChatMemberUpdated

from .. import keyboards, texts
from ..context import AppContext
from ..services.permissions import missing_group_rights
from ..telegram_gateway import member_info_from
from .common import ask_owner_to_connect, connect_group, is_group_owner, is_main_bot, owns_group

log = logging.getLogger(__name__)
router = Router(name="members")


@router.chat_member()
async def on_chat_member(event: ChatMemberUpdated, app: AppContext) -> None:
    chat_id = event.chat.id
    user_id = event.new_chat_member.user.id
    if app.panel_bot_id == app.gw.bot_id and event.new_chat_member.status == "creator":
        async with app.repo.owner.lock(chat_id):
            await app.repo.owner.creator_changed(chat_id, user_id)
    # Повышение/понижение администратора в управляемой группе.
    group = await app.repo.get_group(chat_id)
    if group is not None and not owns_group(app, group):
        return
    if group is not None:
        admin_statuses = ("administrator", "creator")
        app.perms.invalidate(
            chat_id,
            user_id,
            admin_changed=event.old_chat_member.status in admin_statuses
            or event.new_chat_member.status in admin_statuses,
        )
        await _track_ban(app, event)
        if (
            group.marriage_auto
            and member_info_from(event.old_chat_member).is_member
            and not member_info_from(event.new_chat_member).is_member
        ):
            marriage = await app.repo.marriage_of(chat_id, user_id)
            info = await app.perms.member(chat_id, user_id, fresh=True) if marriage else None
            if marriage and info and not info.is_member:
                await app.repo.end_marriage(chat_id, marriage.id, left_at=int(event.date.timestamp()))
    # Подписка/отписка на обязательный ресурс — сбрасываем кэш проверки.
    if await app.repo.groups_for_resource(chat_id):
        app.subs.invalidate(chat_id, user_id)
        log.debug("chat_member %s: %s → %s", chat_id, user_id, event.new_chat_member.status)


@router.my_chat_member()
async def on_my_chat_member(event: ChatMemberUpdated, app: AppContext) -> None:
    """Бота добавили в группу, повысили, понизили или удалили."""
    if event.chat.type not in ("group", "supergroup"):
        return
    chat_id = event.chat.id
    info = member_info_from(event.new_chat_member)
    old = member_info_from(event.old_chat_member)
    if app.panel_bot_id == event.new_chat_member.user.id:
        await app.repo.owner.track_chat(app.panel_bot_id, chat_id, event.chat.title or str(chat_id), info.is_member)
    app.perms.invalidate(chat_id, app.gw.bot_id)
    group = await app.repo.get_group(chat_id)
    personal = None if is_main_bot(app) else await app.repo.get_personal_bot_by_telegram_id(app.gw.bot_id)
    if personal is not None:
        if info.is_member:
            await app.repo.add_bot_group(personal.id, chat_id, chat_id, event.chat.title or str(chat_id))
        elif group is None or not owns_group(app, group):
            await app.repo.remove_bot_group(personal.id, chat_id)

    if group is not None and not owns_group(app, group):
        return

    if group is None:
        just_added = old.status in ("left", "kicked") and info.status in ("member", "administrator", "restricted")
        if not just_added:
            return
        adder = event.from_user
        if adder is not None:
            await app.repo.remember_bot_adder(chat_id, adder.id, adder.full_name)
        if adder and await is_group_owner(app, chat_id, adder.id):
            # Добавил владелец — подключаем сразу, без команд.
            group = await connect_group(app, chat_id, event.chat.title or str(chat_id), adder.id, adder.full_name)
            await app.gw.send_message(
                chat_id, texts.setup_done(group, missing_group_rights(info)), keyboards.open_settings(app.bot_username)
            )
            log.info("Группа %s подключена при добавлении бота (%s)", chat_id, adder.id)
        else:
            await ask_owner_to_connect(app, chat_id)
        return

    # Фиксируем Telegram-инициатора добавления бота отдельно от пользователя,
    # который позже нажал «Подключить группу» в личке. Не угадываем неизвестного.
    just_added = old.status in ("left", "kicked") and info.status in ("member", "administrator", "restricted")
    if just_added and event.from_user is not None:
        await app.repo.update_group(
            chat_id,
            bot_added_by=event.from_user.id,
            bot_added_by_name=(event.from_user.full_name or "")[:128] or None,
        )

    if info.status in ("left", "kicked"):
        # Обычная группа, ставшая супергруппой, тоже «теряет» бота — её данные переносим.
        new_id = await app.gw.migrated_to(chat_id) if event.chat.type == "group" else None
        if new_id:
            await app.repo.migrate_group(chat_id, new_id)
            if app.panel_bot_id == event.new_chat_member.user.id:
                await app.repo.owner.track_chat(app.panel_bot_id, new_id, group.title, True)
            log.info("Миграция группы %s → %s (при выходе бота)", chat_id, new_id)
            return
        if personal is not None:
            await app.repo.remove_bot_group(personal.id, chat_id)
            return
        await app.repo.delete_group(chat_id)
        log.warning("Бота удалили из группы %s — данные группы удалены", chat_id)
        return
    need = missing_group_rights(info)
    if need:
        # Сообщаем администраторам, каких прав не хватает.
        await app.gw.send_message(chat_id, texts.rights_alert(group.title, need))


async def _track_ban(app: AppContext, event: ChatMemberUpdated) -> None:
    """Банлист и мутлист: наказания вручную в Telegram и другими ботами тоже
    попадают в списки, снятие (в том числе вручную) — убирает."""
    new, old = event.new_chat_member, event.old_chat_member
    user = new.user
    new_info, old_info = member_info_from(new), member_info_from(old)
    if new_info.is_member:
        # Пополняем базу для /all: chat_member приходит и для тех, кто ещё
        # ничего не писал (бот должен быть администратором группы).
        await app.repo.remember_username(user.username, user.id)
        await app.repo.note_member(
            event.chat.id,
            user.id,
            user.full_name or (f"@{user.username}" if user.username else str(user.id)),
            username=user.username,
            is_bot=user.is_bot,
            joined_at=int(event.date.timestamp()) if not old_info.is_member else None,
        )
    if not new_info.is_member:
        await app.repo.forget_member(event.chat.id, user.id)  # для /all
    if new.status == "kicked":
        until = getattr(new, "until_date", None)
        ts = int(until.timestamp()) if until else 0
        by = event.from_user.id if event.from_user else None
        await app.repo.add_ban(event.chat.id, user.id, user.full_name, max(0, ts), "", by, overwrite=False)
    elif old.status == "kicked":
        await app.repo.remove_ban(event.chat.id, user.id)
    # Мутлист: «ограничен без права писать» — мут, вручную в Telegram тоже.
    if _muted(new):
        until = getattr(new, "until_date", None)
        ts = int(until.timestamp()) if until else 0
        by = event.from_user.id if event.from_user else None
        await app.repo.add_mute(event.chat.id, user.id, user.full_name, max(0, ts), "", by, overwrite=False)
    elif _muted(old):
        await app.repo.remove_mute(event.chat.id, user.id)


def _muted(member) -> bool:
    return member.status == "restricted" and getattr(member, "can_send_messages", True) is False
