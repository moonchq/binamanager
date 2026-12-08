"""Проверка прав: администраторы группы и права самого бота."""

from __future__ import annotations

import time
from typing import Callable, Iterable

from ..telegram_gateway import ChatUnavailable, Gateway, MemberInfo
from .cache import TTLCache

ADMIN_TTL = 300  # событие chat_member сбрасывает кэш раньше


class Permissions:
    def __init__(
        self,
        gw: Gateway,
        clock: Callable[[], float] = time.monotonic,
        owner_ids: Iterable[int] = (),
    ) -> None:
        self.gw = gw
        self._admins: TTLCache[bool] = TTLCache(clock=clock)
        self._members: TTLCache[MemberInfo] = TTLCache(clock=clock)
        # Список админов группы: один запрос на группу вместо запроса на
        # каждого нового участника, который что-то написал.
        self._admin_lists: TTLCache[frozenset[int]] = TTLCache(max_size=10_000, clock=clock)
        self.owner_ids = frozenset(owner_ids)

    def is_owner(self, user_id: int) -> bool:
        """Владелец бота (OWNER_IDS в .env)."""
        return user_id in self.owner_ids

    async def is_admin(self, chat_id: int, user_id: int, fresh: bool = False) -> bool:
        """Администратор группы. Владелец бота считается администратором
        везде, даже без прав в самой группе: панель, команды и все
        исключения из проверок работают для него всегда."""
        if self.is_owner(user_id):
            return True
        key = (chat_id, user_id)
        if not fresh:
            cached = self._admins.get(key)
            if cached is not None:
                return cached
            admins = await self._admin_list(chat_id)
            if admins is not None:
                return user_id in admins
        try:
            info = await self.gw.get_member(chat_id, user_id)
        except ChatUnavailable:
            return False
        self._admins.set(key, info.is_admin, ADMIN_TTL)
        return info.is_admin

    async def _admin_list(self, chat_id: int) -> frozenset[int] | None:
        admins = self._admin_lists.get(chat_id)
        if admins is None:
            found = await self.gw.list_admins(chat_id)
            if not found:
                return None  # ошибка запроса (в группе всегда есть хотя бы бот) — спросим по одному
            admins = frozenset(a.user_id for a in found)
            self._admin_lists.set(chat_id, admins, ADMIN_TTL)
        return admins

    async def member(self, chat_id: int, user_id: int, fresh: bool = False) -> MemberInfo | None:
        """Статус участника в Telegram (кэш на ADMIN_TTL). None — чат недоступен."""
        key = (chat_id, user_id)
        if not fresh:
            cached = self._members.get(key)
            if cached is not None:
                return cached
        try:
            info = await self.gw.get_member(chat_id, user_id)
        except ChatUnavailable:
            return None
        self._members.set(key, info, ADMIN_TTL)
        self._admins.set(key, info.is_admin, ADMIN_TTL)
        return info

    def invalidate(self, chat_id: int, user_id: int, admin_changed: bool = True) -> None:
        """admin_changed=False — обычный вход/выход участника: список админов не трогаем."""
        self._admins.pop((chat_id, user_id))
        self._members.pop((chat_id, user_id))
        if admin_changed:
            self._admin_lists.pop(chat_id)

    async def bot_rights(self, chat_id: int) -> MemberInfo | None:
        try:
            return await self.gw.get_member(chat_id, self.gw.bot_id)
        except ChatUnavailable:
            return None


def missing_group_rights(info: MemberInfo | None) -> list[str]:
    """Чего не хватает боту в управляемой группе (человекочитаемо)."""
    if info is None or info.status in ("left", "kicked"):
        return ["бот не состоит в группе"]
    if not info.is_admin:
        return ["сделайте бота администратором группы"]
    need = []
    if not info.can_delete_messages:
        need.append("«Удаление сообщений»")
    if not info.can_restrict_members:
        need.append("«Блокировка участников» (ограничение)")
    return need
