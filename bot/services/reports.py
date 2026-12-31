"""Жалобы участников («репорт» ответом на сообщение).

Жалоба уходит в личку модераторам группы с кнопками решения. Хранится
в памяти сутки: этого хватает, чтобы все копии жалобы обновились после
решения. После перезапуска бота кнопки старых жалоб тоже работают —
просто обновится только та копия, где нажали."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field

from .cache import TTLCache

REPORT_COOLDOWN = 60  # одна жалоба в минуту от человека в группе
REPORT_TTL = 86400
MAX_RECIPIENTS = 15  # столько модераторов получат жалобу в личку


@dataclass
class Report:
    group_id: int
    group_title: str
    reporter_id: int
    reporter_name: str
    target_id: int
    target_name: str
    message_id: int
    excerpt: str
    link: str
    reason: str = ""
    dms: list[tuple[int, int]] = field(default_factory=list)
    resolved: str | None = None
    processing: bool = False


class Reports:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._cooldown: TTLCache[bool] = TTLCache(clock=clock)
        self._items: TTLCache[Report] = TTLCache(max_size=20_000, clock=clock)

    def allow(self, group_id: int, reporter_id: int) -> bool:
        key = (group_id, reporter_id)
        if self._cooldown.get(key):
            return False
        self._cooldown.set(key, True, REPORT_COOLDOWN)
        return True

    def get(self, group_id: int, message_id: int) -> Report | None:
        return self._items.get((group_id, message_id))

    def add(self, report: Report) -> None:
        self._items.set((report.group_id, report.message_id), report, REPORT_TTL)


def message_link(chat_id: int, username: str | None, message_id: int) -> str:
    if username:
        return f"https://t.me/{username}/{message_id}"
    internal = str(chat_id)
    internal = internal[4:] if internal.startswith("-100") else internal.lstrip("-")
    return f"https://t.me/c/{internal}/{message_id}"
