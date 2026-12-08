"""«Пинг» — жив ли бот и как быстро отвечает; «бэкап» — копия базы владельцу.

Пинг: любой в личке; в группе — с паузой 5 с на чат (владелец — без паузы).
Владелец бота видит подробности: задержка до Telegram, время работы, скорость
обработки, память, база, последняя резервная копия."""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
import platform
import time

import aiogram
from aiogram import Bot, Router
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.filters import Filter
from aiogram.types import FSInputFile, Message

from .. import texts
from ..backup import caption, list_backups, make_backup
from ..context import AppContext
from ..services.cache import TTLCache
from ..services.ranks import Rank
from ..services.stats import memory_mb

log = logging.getLogger(__name__)
router = Router(name="service")

# Как можно написать «пинг» (регистр, / ! . в начале и знаки в конце не важны).
PING_WORDS = frozenset({
    "ping", "пинг", "пинк", "понг", "pong", "тест бота",
    "бот", "бот жив", "бот живой", "ты жив", "ты живой", "жив", "живой", "бот тут", "бот на месте",
})
# «бот», «жив» и «живой» — частые слова; без «?» или префикса это не пинг.
NEED_MARK = frozenset({"бот", "жив", "живой"})
BACKUP_WORDS = frozenset({"backup", "бэкап", "бекап", "резервная копия", "копия базы"})
GROUP_PAUSE = 5.0
_pauses: TTLCache[bool] = TTLCache(max_size=10_000)


def _normalize(text: str | None, bot_username: str) -> tuple[str, bool]:
    """(слова команды, был ли префикс или «?»)."""
    if not text:
        return "", False
    t = text.strip().lower()
    marked = t[:1] in "/!." or t.endswith("?")
    t = t.lstrip("/!.").rstrip("?!. ")
    head, _, mention = t.partition("@")
    if mention:
        if mention.split()[0] != bot_username.lower():
            return "", False
        t = head
    return " ".join(t.split()), marked


class PingFilter(Filter):
    async def __call__(self, message: Message, app: AppContext) -> bool:
        if message.from_user is None or message.from_user.is_bot:
            return False
        words, marked = _normalize(message.text, app.bot_username)
        return words in PING_WORDS and (marked or words not in NEED_MARK)


class BackupFilter(Filter):
    async def __call__(self, message: Message, app: AppContext) -> bool:
        if message.chat.type != "private" or message.from_user is None:
            return False
        words, _ = _normalize(message.text, app.bot_username)
        return words in BACKUP_WORDS and app.perms.is_owner(message.from_user.id)


@router.message(PingFilter())
async def ping(message: Message, bot: Bot, app: AppContext) -> None:
    chat_id, uid = message.chat.id, message.from_user.id
    private = message.chat.type == "private"
    owner = app.perms.is_owner(uid)
    staff = owner or private or await app.ranks.of(chat_id, uid) > Rank.NONE
    if not private and not owner:
        if _pauses.get(chat_id):
            if staff:
                return
            raise SkipHandler()  # обычное сообщение — пусть его проверит защита группы
        _pauses.set(chat_id, True, GROUP_PAUSE)

    start = time.perf_counter()
    await bot.get_me()  # настоящий запрос к Telegram, без кэша
    latency = (time.perf_counter() - start) * 1000
    text = await _full(app, latency) if owner else texts.ping_short(latency)

    if private:
        await app.gw.send_message(chat_id, text)
    else:
        await app.tidy.transient(chat_id, text, delay=30)
        app.tidy.later(chat_id, message.message_id, 30)
        if not staff:
            raise SkipHandler()


async def _full(app: AppContext, latency: float) -> str:
    stats = app.stats
    db_size = backup_at = None
    if app.db_path is not None and app.db_path.exists():
        db_size = app.db_path.stat().st_size / 1024 / 1024
        backups = list_backups(app.db_path)
        if backups:
            backup_at = dt.datetime.fromtimestamp(backups[0].stat().st_mtime)
    loop = type(asyncio.get_running_loop()).__module__.split(".")[0]
    return texts.ping_full(
        latency=latency, uptime=stats.uptime, updates=stats.updates, avg_ms=stats.avg_ms,
        max_ms=stats.max_ms, sample=stats.sample, memory=memory_mb(), db_mb=db_size,
        groups=len(await app.repo.list_groups()), loop="uvloop" if loop == "uvloop" else "asyncio",
        backup_at=backup_at, versions=f"Python {platform.python_version()} · aiogram {aiogram.__version__}",
    )


@router.message(BackupFilter())
async def backup_now(message: Message, bot: Bot, app: AppContext) -> None:
    if app.db_path is None or not app.db_path.exists():
        await app.gw.send_message(message.chat.id, texts.BACKUP_NO_DB)
        return
    path = await asyncio.to_thread(make_backup, app.db_path)
    await bot.send_document(message.chat.id, FSInputFile(path), caption=caption(path))
    log.info("Копия базы по команде владельца %s: %s", message.from_user.id, path.name)
