"""Общие помощники обработчиков."""

from __future__ import annotations

from .. import texts
from ..context import AppContext
from ..models import Group
from ..services.permissions import missing_group_rights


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
    """Подключённые группы, где пользователь сейчас администратор."""
    result = []
    for group in await app.repo.list_groups():
        if await app.perms.is_admin(group.chat_id, user_id):
            result.append(group)
    return result
