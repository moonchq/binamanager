"""Куда ведёт ссылка Telegram: публичная страница t.me/<имя> показывает тип
(бот, канал, группа, человек), название и описание — без входа и без Bot API.

Результат кэшируется на сутки (неудача — на час), одновременно не больше
нескольких запросов. Нет сети или t.me не ответил — None: решение принимается
по остальным признакам."""

from __future__ import annotations

import asyncio
import html
import logging
import re
import time
from dataclasses import dataclass

import aiohttp

from .cache import TTLCache

log = logging.getLogger(__name__)

TIMEOUT = aiohttp.ClientTimeout(total=5)
OK_TTL = 86400
FAIL_TTL = 3600
PARALLEL = 4

_META = re.compile(r'<meta property="og:(title|description)" content="([^"]*)"')
_EXTRA = re.compile(r'class="tgme_page_extra">([^<]*)')
_ACTION = re.compile(r'class="tgme_action_button_new[^"]*"[^>]*>([^<]*)')

KIND_LABEL = {"bot": "бота", "channel": "канал", "group": "группу", "user": "человека", "unknown": "чат"}


@dataclass(frozen=True)
class TgTarget:
    key: str  # «name» или «+invite»
    kind: str  # bot | channel | group | user | unknown
    title: str = ""
    description: str = ""

    @property
    def label(self) -> str:
        return KIND_LABEL.get(self.kind, "чат")

    @property
    def text(self) -> str:
        return f"{self.title}\n{self.description}"


def parse_page(key: str, page: str) -> TgTarget:
    meta = {k: html.unescape(v) for k, v in _META.findall(page)}
    title, desc = meta.get("title", ""), meta.get("description", "")
    extra = " ".join(html.unescape(e) for e in _EXTRA.findall(page)).lower()
    action = " ".join(_ACTION.findall(page)).lower()
    if title.startswith("Telegram: Contact @") and not desc and not extra.strip():
        return TgTarget(key, "unknown")  # такого имени нет или страница пустая
    if "start bot" in action or "monthly users" in extra or key.lower().endswith("bot"):
        kind = "bot"
    elif "subscriber" in extra:
        kind = "channel"
    elif "member" in extra:
        kind = "group"
    elif title:
        kind = "user"
    else:
        kind = "unknown"
    return TgTarget(key, kind, title, desc)


class LinkInspector:
    def __init__(self, clock=time.monotonic) -> None:
        self._cache: TTLCache[TgTarget | bool] = TTLCache(max_size=20_000, clock=clock)
        self._limit = asyncio.Semaphore(PARALLEL)
        self._session: aiohttp.ClientSession | None = None

    async def inspect(self, key: str) -> TgTarget | None:
        cached = self._cache.get(key.lower())
        if cached is not None:
            return cached or None
        target = await self._fetch(key)
        self._cache.set(key.lower(), target or False, OK_TTL if target else FAIL_TTL)
        return target

    async def _fetch(self, key: str) -> TgTarget | None:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(trust_env=True, timeout=TIMEOUT,
                                                  headers={"Accept-Language": "en"})
        try:
            async with self._limit, self._session.get(f"https://t.me/{key}") as resp:
                if resp.status != 200:
                    return None
                return parse_page(key, await resp.text())
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            log.info("t.me/%s: %s", key, e)
            return None

    async def close(self) -> None:
        if self._session is not None:
            await self._session.close()
