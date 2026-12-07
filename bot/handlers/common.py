"""Общие помощники обработчиков."""

from __future__ import annotations

from .. import texts
from ..context import AppContext
from ..models import Group
from ..services.permissions import missing_group_rights
from ..services.ranks import Rank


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
    """Подключённые группы, где пользователю доступны настройки
    (владелец, заместитель, главный администратор)."""
    result = []
    for group in await app.repo.list_groups():
        if await app.ranks.of(group.chat_id, user_id) >= Rank.HEAD:
            result.append(group)
    return result


async def connect_group(app: AppContext, chat_id: int, title: str, user_id: int, name: str | None = None) -> Group:
    """Подключить группу. Кто подключил впервые и не владелец — становится
    главным администратором, чтобы сразу открыть настройки."""
    is_new = await app.repo.get_group(chat_id) is None
    group = await app.repo.register_group(chat_id, title)
    if is_new and await app.ranks.of(chat_id, user_id, fresh=True) < Rank.HEAD:
        await app.repo.set_rank(chat_id, user_id, Rank.HEAD, user_id, name=name)
    return group


async def can_configure(app: AppContext, chat_id: int, user_id: int) -> bool:
    return await app.ranks.allowed(chat_id, user_id, "settings")
