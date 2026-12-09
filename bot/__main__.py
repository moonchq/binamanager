"""Запуск: python -m bot"""

from __future__ import annotations

import asyncio
import gc
import logging
import sys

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
from .handlers import (captcha, group, inline, members, mention_all, moderation, panel, perms, private, reports,
                       selfcare, service)
from .help_docs import SECTIONS
from .repository import Repository
from .services.speech import SpeechToText
from .services.telegraph import publish_help
from .services.tglinks import LinkInspector
from .telegram_gateway import AiogramGateway, RateLimitMiddleware

log = logging.getLogger("bot")

# В личке всё доступно кнопками; команды — для привычки.
# В меню «/» — только основное. Остальные команды работают и с /, и словами
# (мут, бан, банлист…) — подсказка: «мут?», полный список — /help.
PRIVATE_COMMANDS = [
    BotCommand(command="start", description="Главное меню"),
    BotCommand(command="help", description="Справка и поиск: /help мут"),
    BotCommand(command="setup", description="Мои группы и настройки"),
    BotCommand(command="status", description="Состояние защиты"),
]
GROUP_COMMANDS = [
    BotCommand(command="help", description="Справка; подсказка по команде: мут?"),
    BotCommand(command="setup", description="Подключить защиту"),
    BotCommand(command="status", description="Состояние защиты"),
]
POLL_CONCURRENCY = 200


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


def build_dispatcher() -> Dispatcher:
    dp = Dispatcher(storage=MemoryStorage())
    # service («пинг») и moderation раньше group: команды до общей проверки сообщений.
    dp.include_routers(
        service.router, selfcare.router, perms.router, mention_all.router, moderation.router, group.router,
        private.router, panel.router, reports.router, captcha.router, members.router, inline.router
    )
    dp.message.outer_middleware(_note_requests)
    dp.errors.register(on_error)
    return dp


async def _note_requests(handler, event, data):
    """Человек позвал бота (команда, @…bot, ответ боту) — для чистки рекламы:
    минуту ответы ботов считаются ответом на просьбу, а не самодеятельностью."""
    app = data.get("app")
    user = event.from_user
    if app is not None and event.chat.type in ("group", "supergroup") and user is not None and not user.is_bot:
        app.ads.note_human(event)
    return await handler(event, data)


# В Python 3.14.0–3.14.4 сборщик мусора инкрементный (в 3.14.5 его откатили). С ним
# gc.freeze() в 3,4 раза увеличивает общее время сборок, поэтому там его не включаем.
INCREMENTAL_GC = (3, 14, 0) <= sys.version_info[:3] <= (3, 14, 4)


def _freeze_startup_objects() -> bool:
    """Объекты, созданные при запуске (модули aiogram, модели pydantic, роутеры — ~300 тыс.),
    живут до выключения. gc.freeze() убирает их из обходов сборщика мусора. Замер на 3.14.6,
    100 групп, 100 тыс. сообщений: самая долгая пауза 249 → 146 мс, всё время сборок
    7,97 → 6,07 с. Память не меняется. Приём из документации модуля gc."""
    if INCREMENTAL_GC:
        return False
    gc.collect()
    gc.freeze()
    return True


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
    app = build_context(repo, gw, cfg.sub_cache_ttl, cfg.sub_negative_ttl, cfg.owner_ids, LinkInspector())
    if cfg.owner_ids:
        log.info("Владельцы бота: %s", ", ".join(map(str, sorted(cfg.owner_ids))))

    await bot.set_my_commands(PRIVATE_COMMANDS, scope=BotCommandScopeAllPrivateChats())
    await bot.set_my_commands(GROUP_COMMANDS, scope=BotCommandScopeAllGroupChats())
    await _configure_bot(bot)
    app.help_url = await publish_help(repo, me.username or "", SECTIONS)
    if cfg.stt_api_key:
        app.speech = SpeechToText(cfg.stt_api_key, cfg.stt_base_url, cfg.stt_model, cfg.stt_max_seconds)
        log.info("Расшифровка голосовых: %s", cfg.stt_model)

    app.db_path = db_path(cfg.database_url)
    dp = build_dispatcher()
    allowed = dp.resolve_used_update_types()  # включает chat_member — без него Telegram его не пришлёт
    log.info("Бот @%s запущен, updates: %s", me.username, ", ".join(allowed))
    _freeze_startup_objects()
    try:
        # Обновления обрабатываются параллельно, но не больше POLL_CONCURRENCY
        # сразу: при налёте спамеров очередь не съест память сервера.
        await dp.start_polling(
            bot, app=app, allowed_updates=allowed, tasks_concurrency_limit=POLL_CONCURRENCY
        )
    finally:
        await app.tidy.close()
        if app.speech is not None:
            await app.speech.close()
        if app.ads.inspector is not None:
            await app.ads.inspector.close()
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
