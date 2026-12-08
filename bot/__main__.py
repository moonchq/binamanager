"""Запуск: python -m bot"""

from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import ErrorEvent
from aiogram.types import BotCommand, BotCommandScopeAllGroupChats, BotCommandScopeAllPrivateChats

from .config import load_config
from .context import build_context
from .database import create_engine, make_sessionmaker, optimize
from . import texts
from .backup import db_path
from .handlers import captcha, group, inline, members, moderation, panel, private, reports, service
from .help_docs import SECTIONS
from .repository import Repository
from .services.stats import Stats, StatsMiddleware
from .services.telegraph import publish_help
from .telegram_gateway import AiogramGateway, RateLimitMiddleware

log = logging.getLogger("bot")

# В личке всё доступно кнопками; команды — для привычки.
PRIVATE_COMMANDS = [
    BotCommand(command="start", description="Главное меню"),
    BotCommand(command="help", description="Справка и поиск: /help мут"),
    BotCommand(command="ping", description="Жив ли бот и как быстро отвечает"),
]
POLL_CONCURRENCY = 200

# В группе у каждой команды есть русские алиасы без слэша: мут, бан, кик…
GROUP_COMMANDS = [
    BotCommand(command="report", description="Пожаловаться модераторам (ответом)"),
    BotCommand(command="mute", description="Мут: без срока — 1 час, 30 — 30 часов, 30м"),
    BotCommand(command="unmute", description="Снять мут"),
    BotCommand(command="ban", description="Бан: без срока — навсегда"),
    BotCommand(command="unban", description="Снять бан"),
    BotCommand(command="kick", description="Исключить, можно вернуться"),
    BotCommand(command="banlist", description="Кто забанен"),
    BotCommand(command="amnesty", description="Разбанить всех"),
    BotCommand(command="warn", description="Предупреждение"),
    BotCommand(command="unwarn", description="Снять предупреждение"),
    BotCommand(command="del", description="Удалить сообщение (ответом)"),
    BotCommand(command="staff", description="Состав модерации"),
    BotCommand(command="rank", description="Мой ранг"),
    BotCommand(command="promote", description="Назначить ранг"),
    BotCommand(command="demote", description="Снять ранг"),
    BotCommand(command="setup", description="Подключить защиту"),
    BotCommand(command="status", description="Состояние защиты"),
    BotCommand(command="ping", description="Жив ли бот и как быстро отвечает"),
    BotCommand(command="help", description="Справка; подсказка по команде: /mute?"),
]


async def on_error(event: ErrorEvent) -> bool:
    """Ошибки Telegram, которые не должны прерывать работу и засорять лог."""
    exc = event.exception
    if isinstance(exc, TelegramBadRequest) and "query is too old" in exc.message.lower():
        log.info("Пропущено устаревшее нажатие кнопки")
        return True
    if isinstance(exc, TelegramForbiddenError):
        log.info("Telegram отказал в доступе: %s", exc.message)
        return True
    log.error("Ошибка при обработке обновления", exc_info=exc)
    return True


async def _configure_bot(bot: Bot) -> None:
    """Режимы бота, без которых не работают новые функции:
    * Bot-to-Bot — чтобы видеть сообщения других ботов (чистка рекламы;
      Telegram присылает их ботам-администраторам группы);
    * inline — поиск по справке «@бот мут» в любом чате."""
    try:
        await bot.set_my_settings(
            can_communicate_with_bots=True,
            supports_inline_queries=True,
            inline_query_placeholder="Поиск по справке: мут, бан, реклама…",
        )
    except TelegramBadRequest as e:
        log.warning("setMySettings: %s — включите Bot-to-Bot и inline в @BotFather", e.message)
    # Описание бота — из texts.py; меняем, только если отличается.
    try:
        if (await bot.get_my_description()).description != texts.BOT_DESCRIPTION:
            await bot.set_my_description(texts.BOT_DESCRIPTION)
        if (await bot.get_my_short_description()).short_description != texts.BOT_SHORT_DESCRIPTION:
            await bot.set_my_short_description(texts.BOT_SHORT_DESCRIPTION)
    except TelegramBadRequest as e:
        log.warning("Описание бота: %s", e.message)


def build_dispatcher(stats: Stats | None = None) -> Dispatcher:
    dp = Dispatcher(storage=MemoryStorage())
    if stats is not None:
        dp.update.outer_middleware(StatsMiddleware(stats))
    # service («пинг») и moderation раньше group: команды до общей проверки сообщений.
    dp.include_routers(
        service.router, moderation.router, group.router, private.router, panel.router, reports.router, captcha.router,
        members.router, inline.router
    )
    dp.errors.register(on_error)
    return dp


async def main() -> None:
    cfg = load_config()
    logging.basicConfig(
        level=cfg.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    logging.getLogger("aiogram.event").setLevel(logging.WARNING)

    engine = await create_engine(cfg.database_url)
    repo = Repository(make_sessionmaker(engine))

    bot = Bot(cfg.bot_token, default=DefaultBotProperties(parse_mode="HTML"))
    bot.session.middleware(RateLimitMiddleware(cfg.api_rps))
    me = await bot.get_me()
    gw = AiogramGateway(bot, me.id, me.username or "")
    app = build_context(repo, gw, cfg.sub_cache_ttl, cfg.sub_negative_ttl, cfg.owner_ids)
    if cfg.owner_ids:
        log.info("Владельцы бота: %s", ", ".join(map(str, sorted(cfg.owner_ids))))

    await bot.set_my_commands(PRIVATE_COMMANDS, scope=BotCommandScopeAllPrivateChats())
    await bot.set_my_commands(GROUP_COMMANDS, scope=BotCommandScopeAllGroupChats())
    await _configure_bot(bot)
    app.help_url = await publish_help(repo, me.username or "", SECTIONS)

    app.db_path = db_path(cfg.database_url)
    dp = build_dispatcher(app.stats)
    allowed = dp.resolve_used_update_types()  # включает chat_member — без него Telegram его не пришлёт
    log.info("Бот @%s запущен, updates: %s", me.username, ", ".join(allowed))
    try:
        # Обновления обрабатываются параллельно, но не больше POLL_CONCURRENCY
        # сразу: при налёте спамеров очередь не съест память сервера.
        await dp.start_polling(
            bot, app=app, allowed_updates=allowed, tasks_concurrency_limit=POLL_CONCURRENCY
        )
    finally:
        await app.tidy.close()
        await bot.session.close()
        await optimize(engine)
        await engine.dispose()


def run() -> None:
    """uvloop — более быстрый цикл событий (Linux/macOS); без него — обычный asyncio."""
    try:
        import uvloop
    except ImportError:
        asyncio.run(main())
        return
    uvloop.run(main())


if __name__ == "__main__":
    run()
