"""Журнал действий: каждое действие модерации уходит отдельным сообщением
в канал или группу, выбранные в панели (Group.log_chat_id).

Одна попытка без повторов: если канал недоступен, действие всё равно
выполнено, а в лог процесса пишется предупреждение."""

from __future__ import annotations

import logging

from ..repository import Repository
from ..telegram_gateway import Gateway

log = logging.getLogger(__name__)


class Journal:
    def __init__(self, repo: Repository, gw: Gateway) -> None:
        self.repo = repo
        self.gw = gw

    async def write(self, group_id: int, text: str, keyboard=None) -> bool:
        group = await self.repo.get_group(group_id)
        if group is None or not group.log_chat_id:
            return False
        if await self.gw.send_message(group.log_chat_id, text, keyboard) is None:
            log.warning("Журнал группы %s: канал %s недоступен", group_id, group.log_chat_id)
            return False
        return True
