"""Счётчик сообщений за скользящее окно. Живёт только в памяти: после
перезапуска окна обнуляются (это секунды истории), а состояние
«подозрительный» хранится в БД."""

from __future__ import annotations

from collections import deque


class FloodTracker:
    MAX_KEYS = 100_000

    def __init__(self) -> None:
        self._hits: dict[tuple[int, int], deque[float]] = {}
        self._last_album: dict[tuple[int, int], str] = {}

    def hit(self, group_id: int, user_id: int, now: float, window: int, media_group_id: str | None) -> int:
        """Учитывает сообщение и возвращает число сообщений за окно."""
        key = (group_id, user_id)
        q = self._hits.get(key)
        if q is None:
            if len(self._hits) >= self.MAX_KEYS:
                self._gc(now, window)
            q = self._hits[key] = deque()
        while q and q[0] <= now - window:
            q.popleft()
        # Альбом (несколько фото одним действием) считаем одним сообщением.
        if media_group_id and self._last_album.get(key) == media_group_id:
            return len(q)
        if media_group_id:
            self._last_album[key] = media_group_id
        q.append(now)
        return len(q)

    def reset(self, group_id: int, user_id: int) -> None:
        self._hits.pop((group_id, user_id), None)
        self._last_album.pop((group_id, user_id), None)

    def _gc(self, now: float, window: int) -> None:
        for key in [k for k, q in self._hits.items() if not q or q[-1] <= now - window]:
            self._hits.pop(key, None)
            self._last_album.pop(key, None)
        if len(self._hits) >= self.MAX_KEYS * 0.9:  # все активны — забываем самых старых
            for key in list(self._hits)[: self.MAX_KEYS // 10]:
                self._hits.pop(key, None)
                self._last_album.pop(key, None)
