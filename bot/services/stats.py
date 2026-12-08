"""Счётчики для «пинг»: сколько обновлений обработано и за сколько.
Только память процесса, после перезапуска — с нуля."""

from __future__ import annotations

import time
from collections import deque
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware

RECENT = 500  # среднее и максимум — по последним обновлениям


class Stats:
    def __init__(self) -> None:
        self.started = time.monotonic()
        self.updates = 0
        self._recent: deque[float] = deque(maxlen=RECENT)

    def record(self, ms: float) -> None:
        self.updates += 1
        self._recent.append(ms)

    @property
    def uptime(self) -> float:
        return time.monotonic() - self.started

    @property
    def avg_ms(self) -> float:
        return sum(self._recent) / len(self._recent) if self._recent else 0.0

    @property
    def max_ms(self) -> float:
        return max(self._recent, default=0.0)

    @property
    def sample(self) -> int:
        return len(self._recent)


class StatsMiddleware(BaseMiddleware):
    """Время обработки каждого обновления (без ожидания сети на приём)."""

    def __init__(self, stats: Stats) -> None:
        self.stats = stats

    async def __call__(
        self,
        handler: Callable[[Any, dict[str, Any]], Awaitable[Any]],
        event: Any,
        data: dict[str, Any],
    ) -> Any:
        start = time.perf_counter()
        try:
            return await handler(event, data)
        finally:
            self.stats.record((time.perf_counter() - start) * 1000)


def memory_mb() -> float | None:
    """Сколько памяти занимает процесс сейчас (RSS), Linux."""
    try:
        with open("/proc/self/status", encoding="ascii") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) / 1024
    except OSError:
        pass
    return None
