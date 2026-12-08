"""Настройки процесса из переменных окружения (.env)."""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(frozen=True)
class Config:
    bot_token: str
    database_url: str
    log_level: str
    # Сколько секунд помнить, что пользователь подписан на ресурс.
    # 0 — проверять каждое сообщение. Событие chat_member сбрасывает кэш сразу.
    sub_cache_ttl: int
    # Сколько секунд помнить, что пользователь НЕ подписан (защита от лишних
    # запросов при флуде). Держите маленьким: следующее сообщение после
    # подписки должно пройти.
    sub_negative_ttl: int
    # Глобальный лимит исходящих запросов к Bot API в секунду.
    api_rps: float
    # Владельцы бота: полный доступ ко всем группам и функциям, никаких проверок.
    owner_ids: frozenset[int]


def load_config() -> Config:
    load_dotenv()
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("BOT_TOKEN не задан. Скопируйте .env.example в .env и укажите токен.")
    return Config(
        bot_token=token,
        database_url=os.getenv("DATABASE_URL", "sqlite+aiosqlite:///data/bot.db"),
        log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
        sub_cache_ttl=int(os.getenv("SUB_CACHE_TTL", "120")),
        sub_negative_ttl=int(os.getenv("SUB_NEGATIVE_TTL", "3")),
        api_rps=float(os.getenv("API_RPS", "25")),
        owner_ids=_parse_ids(os.getenv("OWNER_IDS", "")),
    )


def _parse_ids(raw: str) -> frozenset[int]:
    ids = set()
    for part in raw.replace(";", ",").split(","):
        part = part.strip()
        if not part:
            continue
        if not part.lstrip("-").isdigit():
            raise RuntimeError(f"OWNER_IDS: «{part}» — не числовой Telegram ID")
        ids.add(int(part))
    return frozenset(ids)
