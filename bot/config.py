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
    # Фиксированный Telegram ID разработчика — единственный доступ к dev-панели.
    dev_id: int = 0
    owner_id: int = 0
    main_bot_id: int = 0
    # Расшифровка голосовых: OpenAI-совместимый API распознавания речи. Пустой ключ — выключено.
    stt_api_key: str = ""
    stt_base_url: str = "https://api.groq.com/openai/v1"
    stt_model: str = "whisper-large-v3-turbo"
    stt_max_seconds: int = 300
    # Проверка картинок и видео на 18+ (OpenAI Moderation, бесплатно). Пустой ключ — только текст.
    openai_api_key: str = ""
    vision_model: str = "omni-moderation-latest"
    nsfw_threshold: float = 0.5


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
        dev_id=_parse_dev_id(os.getenv("DEV_ID", "")),
        owner_id=_optional_id("OWNER_ID"),
        main_bot_id=_optional_id("MAIN_BOT_ID"),
        stt_api_key=os.getenv("STT_API_KEY", "").strip(),
        stt_base_url=os.getenv("STT_BASE_URL", "").strip() or "https://api.groq.com/openai/v1",
        stt_model=os.getenv("STT_MODEL", "").strip() or "whisper-large-v3-turbo",
        stt_max_seconds=int(os.getenv("STT_MAX_SECONDS", "300")),
        openai_api_key=os.getenv("OPENAI_API_KEY", "").strip(),
        vision_model=os.getenv("OPENAI_MODERATION_MODEL", "").strip() or "omni-moderation-latest",
        nsfw_threshold=float(os.getenv("NSFW_THRESHOLD", "0.5")),
    )


def _parse_dev_id(raw: str) -> int:
    """Строгий разбор DEV_ID: отсутствие или нечисловое значение — ошибка запуска."""
    value = (raw or "").strip()
    if not value or not value.isdigit() or int(value) <= 0:
        raise RuntimeError("DEV_ID не задан или не является числовым Telegram ID в .env.")
    return int(value)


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


def _optional_id(name: str) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return 0
    if not raw.isascii() or not raw.isdecimal() or len(raw) > 16 or not 1 <= int(raw) < 2**52:
        raise RuntimeError(f"{name} должен быть положительным Telegram ID.")
    return int(raw)
