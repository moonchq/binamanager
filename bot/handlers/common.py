"""Общие помощники обработчиков."""

from __future__ import annotations

from .. import keyboards, texts
from ..context import AppContext
from ..models import Group
from ..rich import mention
from ..services.permissions import missing_group_rights
from ..services.ranks import REQUIRED, Rank


def menu(app: AppContext, user_id: int):
    """Главное меню под полем ввода: ровно пять пользовательских разделов."""
    return keyboards.main_menu()


async def render_status(app: AppContext, group: Group) -> str:
    since = app.repo.now() - 86400
    return texts.status(
        group,
        await app.repo.list_resources(group.chat_id),
        missing_group_rights(await app.perms.bot_rights(group.chat_id)),
        *await app.repo.group_counts(group.chat_id, since),
    )


async def admin_groups(app: AppContext, user_id: int) -> list[Group]:
    """Подключённые группы, где пользователю доступны настройки (владелец, заместитель).

    В мультибот-режиме показываем только группы, которые обслуживает этот бот."""
    import asyncio

    from ..services.ranks import parse_perms

    rows = await app.repo.groups_with_rank(app.gw.bot_id, is_main_bot(app), user_id)

    async def accessible(group, stored):
        info = await app.perms.member(group.chat_id, user_id)
        rank = app.ranks.resolve(info, stored)
        need = parse_perms(group.perms).get("settings", REQUIRED["settings"])
        return rank >= need

    result: list[Group] = []
    for i in range(0, len(rows), 5):
        batch = rows[i : i + 5]
        allowed = await asyncio.gather(*(accessible(group, stored) for group, stored in batch))
        result.extend(row[0] for row, ok in zip(batch, allowed, strict=True) if ok)
    return result


async def connect_group(app: AppContext, chat_id: int, title: str, user_id: int, name: str | None = None) -> Group:
    """Подключить группу. Кто подключил впервые и не владелец — становится
    заместителем, чтобы сразу открыть настройки."""
    is_new = await app.repo.get_group(chat_id) is None
    group = await app.repo.register_group(
        chat_id,
        title,
        owner_bot_id=app.gw.bot_id,
        added_by=user_id,
        added_by_name=name,
    )
    if is_new and await app.ranks.of(chat_id, user_id, fresh=True) < REQUIRED["settings"]:
        await app.repo.set_rank(chat_id, user_id, Rank.DEPUTY, user_id, name=name)
    # Группа, подключённая персональным ботом, привязывается к нему в bot_groups.
    # Чужую группу (owner_bot_id другого бота) не привязываем и не перехватываем.
    main = getattr(app, "main_bot_id", None)
    if main is not None and app.gw.bot_id != main and owns_group(app, group):
        personal = await app.repo.get_personal_bot_by_telegram_id(app.gw.bot_id)
        if personal is not None:
            await app.repo.add_bot_group(personal.id, chat_id, chat_id, title)
    return group


async def is_group_owner(app: AppContext, chat_id: int, user_id: int) -> bool:
    """Владелец группы в Telegram: подключает и удаляет группу."""
    return await app.ranks.of(chat_id, user_id, fresh=True) >= Rank.OWNER


async def owner_mention(app: AppContext, chat_id: int) -> str | None:
    """Ссылка на владельца группы; None, если он скрыт (анонимен) или неизвестен."""
    for a in await app.gw.list_admins(chat_id):
        if a.status == "creator" and not a.is_anonymous:
            return mention(a.user_id, a.name)
    return None


async def ask_owner_to_connect(app: AppContext, chat_id: int) -> None:
    """Бота добавил не владелец — просим владельца подключить защиту."""
    await app.gw.send_message(
        chat_id, texts.group_added(await owner_mention(app, chat_id)), keyboards.group_connect(chat_id)
    )


async def group_invite(app: AppContext, group: Group, username: str | None = None) -> str | None:
    """Ссылка на группу: публичная — t.me/имя, иначе постоянное приглашение бота
    (создаётся один раз и запоминается; нужно право «Пригласительные ссылки»)."""
    if username:
        return f"https://t.me/{username}"
    if group.invite_link:
        return group.invite_link
    link = await app.gw.create_invite(group.chat_id, texts.INVITE_GROUP_NAME, None, None)
    if link:
        await app.repo.update_group(group.chat_id, invite_link=link)
    return link


async def can_configure(app: AppContext, chat_id: int, user_id: int) -> bool:
    """Право на настройки и принадлежность группы этому боту."""
    group = await app.repo.get_group(chat_id)
    if group is None or not owns_group(app, group):
        return False
    return await app.ranks.allowed(chat_id, user_id, "settings")


def owns_group(app: AppContext, group: Group | None) -> bool:
    """Управляет ли этот бот группой. Старые группы без owner_bot_id — только основной бот.

    Нужно, чтобы несколько ботов в одном процессе не обрабатывали чужие группы."""
    if group is None:
        return True
    if group.owner_bot_id is None:
        return is_main_bot(app)
    return group.owner_bot_id == app.gw.bot_id


def is_main_bot(app: AppContext) -> bool:
    """Это основной бот Bina, а не персональный мультибот.

    Глобальные инструменты — /a, /admin, /backup, ad:* и общая статистика —
    доступны только основному боту. В тестовых контекстах, где main_bot_id
    не задан, бот считается основным."""
    main = getattr(app, "main_bot_id", None)
    return main is None or app.gw.bot_id == main


def is_developer(app: AppContext, user_id: int | None) -> bool:
    """Единственная проверка доступа к панели разработчика.

    Требует основной бот и точное совпадение с фиксированным DEV_ID из
    конфигурации. OWNER_IDS и роли групп здесь намеренно не учитываются.
    """
    if user_id is None or not is_main_bot(app):
        return False
    dev_id = getattr(app, "dev_id", None)
    return dev_id is not None and int(dev_id) == int(user_id)


class StaleGroupError(LookupError):
    """Группа отключена после открытия панели."""


def require_group(group: Group | None) -> Group:
    if group is None:
        raise StaleGroupError
    return group
