"""Проверка обязательной подписки через getChatMember."""

from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable

from ..models import Resource
from ..repository import Repository
from ..telegram_gateway import ChatUnavailable, Gateway
from .cache import TTLCache

log = logging.getLogger(__name__)

# Вызывается, когда бот потерял доступ к обязательному ресурсу.
ResourceErrorHook = Callable[[int, Resource, str], Awaitable[None]]


class SubscriptionService:
    def __init__(
        self,
        repo: Repository,
        gw: Gateway,
        positive_ttl: int = 30,
        negative_ttl: int = 3,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.repo = repo
        self.gw = gw
        self.positive_ttl = positive_ttl
        self.negative_ttl = negative_ttl
        self._cache: TTLCache[bool] = TTLCache(clock=clock)
        self.on_resource_error: ResourceErrorHook | None = None

    async def missing_resources(self, group_id: int, user_id: int) -> list[Resource]:
        """Ресурсы группы, на которые пользователь не подписан."""
        missing: list[Resource] = []
        for res in await self.repo.list_resources(group_id):
            if not await self._is_member(group_id, res, user_id):
                missing.append(res)
        return missing

    async def _is_member(self, group_id: int, res: Resource, user_id: int) -> bool:
        key = (res.chat_id, user_id)
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        try:
            info = await self.gw.get_member(res.chat_id, user_id)
        except ChatUnavailable as e:
            # Бот не может проверить ресурс — не наказываем пользователей
            # за нашу проблему, а сообщаем администратору.
            log.warning("Ресурс %s недоступен для проверки: %s", res.chat_id, e)
            await self.repo.set_resource_error(res.id, str(e)[:250])
            if self.on_resource_error:
                await self.on_resource_error(group_id, res, str(e))
            return True
        if res.error:
            await self.repo.set_resource_error(res.id, None)
        ttl = self.positive_ttl if info.is_member else self.negative_ttl
        self._cache.set(key, info.is_member, ttl)
        return info.is_member

    def invalidate(self, resource_chat_id: int, user_id: int) -> None:
        """Пришло событие chat_member — статус изменился, забываем кэш."""
        self._cache.pop((resource_chat_id, user_id))
