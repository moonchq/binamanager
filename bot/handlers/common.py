"""Общие помощники обработчиков."""

from __future__ import annotations

from .. import keyboards, texts
from ..context import AppContext
from ..models import Group
from ..services.permissions import missing_group_rights
from ..rich import mention
from ..services.ranks import REQUIRED, Rank


def menu(app: AppContext, user_id: int):
    """Главное меню под полем ввода; у владельца бота — ещё «Админ-меню»."""
    return keyboards.main_menu(app.perms.is_owner(user_id))


async def render_status(app: AppContext, group: Group) -> str:
    since = app.repo.now() - 86400
    return texts.status(
        group,
        await app.repo.list_resources(group.chat_id),
        missing_group_rights(await app.perms.bot_rights(group.chat_id)),
        await app.repo.count_trusted(group.chat_id),
        await app.repo.count_punishments(group.chat_id, "mute", since),
        await app.repo.count_punishments(group.chat_id, "captcha", since),
        await app.repo.count_punishments(group.chat_id, "ad", since),
    )


async def admin_groups(app: AppContext, user_id: int) -> list[Group]:
    """Подключённые группы, где пользователю доступны настройки (владелец, заместитель)."""
    result = []
    for group in await app.repo.list_groups():
        if await app.ranks.of(group.chat_id, user_id) >= await app.ranks.required(group.chat_id, "settings"):
            result.append(group)
    return result


async def connect_group(app: AppContext, chat_id: int, title: str, user_id: int, name: str | None = None) -> Group:
    """Подключить группу. Кто подключил впервые и не владелец — становится
    заместителем, чтобы сразу открыть настройки."""
    is_new = await app.repo.get_group(chat_id) is None
    group = await app.repo.register_group(chat_id, title)
    if is_new and await app.ranks.of(chat_id, user_id, fresh=True) < REQUIRED["settings"]:
        await app.repo.set_rank(chat_id, user_id, Rank.DEPUTY, user_id, name=name)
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
    await app.gw.send_message(chat_id, texts.group_added(await owner_mention(app, chat_id)),
                              keyboards.group_connect(chat_id))


async def group_invite(app: AppContext, group: Group, username: str | None = None) -> str | None:
    """Ссылка на группу: публичная — t.me/имя, иначе постоянное приглашение бота
    (создаётся один раз и запоминается; нужно право «Пригласительные ссылки»)."""
    if username:
        return f"https://t.me/{username}"
    if group.invite_link:
        return group.invite_link
    link = await app.gw.create_invite(group.chat_id, "Ссылка группы", None, None)
    if link:
        await app.repo.update_group(group.chat_id, invite_link=link)
    return link


async def can_configure(app: AppContext, chat_id: int, user_id: int) -> bool:
    return await app.ranks.allowed(chat_id, user_id, "settings")
