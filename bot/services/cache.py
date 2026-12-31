"""Простейший TTL-кэш в памяти с ограничением размера."""

from __future__ import annotations

import itertools
import time
from collections.abc import Callable, Hashable


class TTLCache[V]:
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

    def consume(self, key: Hashable, expected: V) -> bool:
        """Одноразовое подтверждение в пределах цикла событий."""
        if self.get(key) != expected:
            return False
        self.pop(key)
        return True

    def pop(self, key: Hashable) -> None:
        self._data.pop(key, None)

    def _evict(self) -> None:
        """Чистим пачкой, а не по одной записи: иначе при переполнении каждая
        вставка обходила бы весь кэш."""
        now = self._clock()
        for key in [k for k, (exp, _) in self._data.items() if exp <= now]:
            self._data.pop(key, None)
        # Всё ещё почти полно — выкидываем самую старую десятую часть (порядок вставки).
        if len(self._data) >= self._max * 0.9:
            for key in list(itertools.islice(self._data, max(1, self._max // 10))):
                self._data.pop(key, None)
