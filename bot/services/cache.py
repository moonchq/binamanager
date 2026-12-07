"""Простейший TTL-кэш в памяти с ограничением размера."""

from __future__ import annotations

import time
from typing import Callable, Generic, Hashable, TypeVar

V = TypeVar("V")


class TTLCache(Generic[V]):
    def __init__(self, max_size: int = 50_000, clock: Callable[[], float] = time.monotonic) -> None:
        self._data: dict[Hashable, tuple[float, V]] = {}
        self._max = max_size
        self._clock = clock

    def get(self, key: Hashable) -> V | None:
        item = self._data.get(key)
        if item is None:
            return None
        expires, value = item
        if expires <= self._clock():
            self._data.pop(key, None)
            return None
        return value

    def set(self, key: Hashable, value: V, ttl: float) -> None:
        if ttl <= 0:
            self._data.pop(key, None)
            return
        if len(self._data) >= self._max:
            self._evict()
        self._data[key] = (self._clock() + ttl, value)

    def pop(self, key: Hashable) -> None:
        self._data.pop(key, None)

    def pop_where(self, predicate: Callable[[Hashable], bool]) -> None:
        for key in [k for k in self._data if predicate(k)]:
            self._data.pop(key, None)

    def _evict(self) -> None:
        now = self._clock()
        for key in [k for k, (exp, _) in self._data.items() if exp <= now]:
            self._data.pop(key, None)
        # Всё ещё переполнено — выкидываем самые старые записи (порядок вставки).
        while len(self._data) >= self._max:
            self._data.pop(next(iter(self._data)))
