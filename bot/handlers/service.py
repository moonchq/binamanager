"""«Пинг» — жив ли бот и как быстро отвечает; «бэкап» — копия базы владельцу;
«ссылка» — ссылка на группу.

Пинг: любой в личке; в группе — с паузой 5 с на чат (владелец — без паузы).
Ссылка: любой в группе (пауза 10 с на чат, состав модерации — без паузы).
Ответом на сообщение — бот сам отправляет ссылку этому человеку в личку
(если тот запускал бота), иначе пишет её в группе с упоминанием."""

from __future__ import annotations

import asyncio
import logging
import time

from aiogram import Bot, Router
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.filters import Filter
from aiogram.types import FSInputFile, Message

from .. import commands, texts
from .. import keyboards as kb
from ..backup import caption, make_backup, postgres_backup
from ..context import AppContext
from ..rich import mention
from ..services.cache import TTLCache
from ..services.ranks import Rank
from .common import group_invite, is_developer, owns_group

log = logging.getLogger(__name__)
router = Router(name="service")

# Как можно написать «пинг» (регистр, / ! . в начале и знаки в конце не важны).
PING_WORDS = frozenset({"ping", *commands.aliases_of("ping")})
# «бот», «жив» и «живой» — частые слова; без «?» или префикса это не пинг.
NEED_MARK = frozenset({"бот", "жив", "живой"})
BACKUP_WORDS = frozenset({"backup", "бэкап", "бекап", "резервная копия", "копия базы"})
GROUP_PAUSE = 5.0
_pauses: TTLCache[bool] = TTLCache(max_size=10_000)
LINK_WORDS = frozenset({"link", *commands.aliases_of("link")})
LINK_PAUSE = 10.0
_link_pauses: TTLCache[bool] = TTLCache(max_size=10_000)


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
        return words in BACKUP_WORDS and is_developer(app, message.from_user.id)


@router.message(PingFilter())
async def ping(message: Message, bot: Bot, app: AppContext) -> None:
    if message.from_user is None:
        return
    chat_id, uid = message.chat.id, message.from_user.id
    private = message.chat.type == "private"
    if not private:
        group = await app.repo.get_group(chat_id)
        if group is not None and not owns_group(app, group):
            raise SkipHandler()
    staff = private or await app.ranks.of(chat_id, uid) > Rank.NONE
    if not private and not is_developer(app, uid):
        if _pauses.get((app.gw.bot_id, chat_id)):
            if staff:
                return
            raise SkipHandler()  # обычное сообщение — пусть его проверит защита группы
        _pauses.set((app.gw.bot_id, chat_id), True, GROUP_PAUSE)

    start = time.perf_counter()
    await bot.get_me()  # настоящий запрос к Telegram, без кэша
    latency = (time.perf_counter() - start) * 1000
    await app.gw.send_message(chat_id, texts.ping(latency, time.monotonic() - app.started))
    if not private and not staff:
        raise SkipHandler()


@router.message(BackupFilter())
async def backup_now(message: Message, bot: Bot, app: AppContext) -> None:
    if message.from_user is None:
        return
    if not is_developer(app, message.from_user.id):
        return
    if not app.postgres_url and (app.db_path is None or not app.db_path.exists()):
        await app.gw.send_message(message.chat.id, texts.BACKUP_NO_DB)
        return
    if app.postgres_url:
        path = await asyncio.to_thread(postgres_backup, app.postgres_url)
    elif app.db_path:
        path = await asyncio.to_thread(make_backup, app.db_path)
    else:
        return
    await bot.send_document(message.chat.id, FSInputFile(path), caption=caption(path))
    log.info("Копия базы по команде владельца %s: %s", message.from_user.id, path.name)


class LinkFilter(Filter):
    async def __call__(self, message: Message, app: AppContext) -> bool:
        if message.chat.type not in ("group", "supergroup") or message.from_user is None or message.from_user.is_bot:
            return False
        if message.sender_chat is not None:
            return False
        words, _ = _normalize(message.text, app.bot_username)
        return words in LINK_WORDS


@router.message(LinkFilter())
async def group_link(message: Message, app: AppContext) -> None:
    if message.from_user is None:
        return
    chat_id, uid = message.chat.id, message.from_user.id
    group = await app.repo.get_group(chat_id)
    if group is None or not owns_group(app, group):
        raise SkipHandler()
    staff = await app.ranks.of(chat_id, uid) > Rank.NONE
    if not staff:
        if _link_pauses.get((app.gw.bot_id, chat_id)):
            raise SkipHandler()
        if (
            group.sub_enabled
            and not await app.repo.is_trusted(chat_id, uid)
            and await app.subs.missing_resources(chat_id, uid)
        ):
            raise SkipHandler()  # не подписан — ссылку не даём, сообщением займётся защита
        _link_pauses.set((app.gw.bot_id, chat_id), True, LINK_PAUSE)

    link = await group_invite(app, group, message.chat.username)
    title = message.chat.title or group.title
    reply = message.reply_to_message
    target = (
        reply.from_user
        if (
            reply is not None
            and reply.sender_chat is None
            and reply.from_user is not None
            and not reply.from_user.is_bot
            and reply.from_user.id != uid
        )
        else None
    )
    if link is None:
        await app.tidy.transient(chat_id, texts.GROUP_LINK_NO_RIGHTS, delay=20)
    elif target is None:
        await app.gw.send_message(chat_id, texts.group_link(title, link), kb.open_group(link))
    else:
        who = mention(target.id, target.full_name)
        if await app.repo.has_started(target.id) and await app.gw.send_message(
            target.id, texts.group_link_dm(title, link), kb.open_group(link)
        ):
            await app.gw.send_message(chat_id, texts.group_link_sent(who))
        else:  # человек не запускал бота — Telegram не даёт написать первым
            await app.gw.send_message(chat_id, texts.group_link(title, link, who), kb.open_group(link))
        log.info("Ссылка на %s для %s от %s", chat_id, target.id, uid)
    if not staff:
        raise SkipHandler()  # обычное сообщение — пусть его проверит защита группы
