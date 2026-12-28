"""Запуск: python -m bot"""

from __future__ import annotations

import asyncio
import copy
import gc
import logging
import shutil
import sys

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import ErrorEvent
from aiogram.types import BotCommandScopeAllGroupChats, BotCommandScopeAllPrivateChats

from .commands import GROUP_BOT_COMMANDS, PRIVATE_BOT_COMMANDS
from .config import load_config
from .context import build_context
from .database import create_engine, make_sessionmaker, optimize
from . import texts
from .backup import db_path
from .handlers import (admin_menu, captcha, group, inline, luna, members, mention_all, moderation,
                       multibots, punishment_panel,
                       owner_panel, panel, perms, private, reports, selfcare, service)
from .help_docs import SECTIONS
from .repository import Repository
from .services.multibots import MultiBotManager
from .services.speech import SpeechToText
from .services.telegraph import publish_help
from .services.tglinks import LinkInspector
from .services.vision import VisionModerator
from .telegram_gateway import AiogramGateway, RateLimitMiddleware

log = logging.getLogger("bot")

# Меню «/» — из единого реестра commands.py. Остальные команды работают
# и с «/», и словами: подсказка «мут?», полный список — /help.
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


def _module_routers():
    return (
        service.router, luna.router, selfcare.router, perms.router, mention_all.router, moderation.router,
        admin_menu.router, owner_panel.router, multibots.router, group.router, private.router,
        punishment_panel.router, panel.router,
        reports.router, captcha.router, members.router, inline.router,
    )


def _clone_routers():
    """Свежие копии роутеров для персонального бота.

    Aiogram запрещает подключать один Router к двум Dispatcher. Копия получает
    собственные наблюдатели и своё FSM-хранилище, а код обработчиков общий."""
    clones = []
    for module in _module_routers():
        router = module
        parent = router._parent_router
        router._parent_router = None
        try:
            clones.append(copy.deepcopy(router))
        finally:
            router._parent_router = parent
    return clones


def build_dispatcher(clone_routers: bool = False) -> Dispatcher:
    dp = Dispatcher(storage=MemoryStorage())
    # service («пинг») и moderation раньше group: команды до общей проверки сообщений.
    dp.include_routers(*(_clone_routers() if clone_routers else _module_routers()))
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
    app = build_context(repo, gw, cfg.sub_cache_ttl, cfg.sub_negative_ttl, cfg.owner_ids, LinkInspector(),
                        dev_id=cfg.dev_id)
    if cfg.openai_api_key:
        app.vision = VisionModerator(cfg.openai_api_key, cfg.vision_model, cfg.nsfw_threshold)
        app.guard.vision = app.vision
        log.info("Проверка 18+ по картинкам: %s", cfg.vision_model)
        if shutil.which("ffmpeg") is None:
            log.warning("ffmpeg не найден: видео и видео-стикеры проверяются только по превью")
        else:
            log.info("Проверка 18+ по видео: кадры через ffmpeg")
    log.info("Разработчик (DEV_ID): %s", cfg.dev_id)

    await bot.set_my_commands(PRIVATE_BOT_COMMANDS, scope=BotCommandScopeAllPrivateChats())
    await bot.set_my_commands(GROUP_BOT_COMMANDS, scope=BotCommandScopeAllGroupChats())
    await _configure_bot(bot)
    app.help_url = await publish_help(repo, me.username or "", SECTIONS)
    if cfg.stt_api_key:
        app.speech = SpeechToText(cfg.stt_api_key, cfg.stt_base_url, cfg.stt_model, cfg.stt_max_seconds)
        log.info("Расшифровка голосовых: %s", cfg.stt_model)

    app.db_path = db_path(cfg.database_url)
    dp = build_dispatcher()

    # Мультиботы: один процесс обслуживает основной и персональные боты.
    # Панель разработчика привязана к фиксированному DEV_ID основного бота;
    # в контексте персонального бота dev_id намеренно не передаётся.
    def _context_for(gw):
        return build_context(
            repo, gw, cfg.sub_cache_ttl, cfg.sub_negative_ttl,
            cfg.owner_ids, app.ads.inspector, app.vision, dev_id=None,
        )

    app.main_bot_id = me.id

    async def _notify_owner(owner_id: int, text: str) -> None:
        await app.gw.send_message(owner_id, text)

    app.multibots = MultiBotManager(
        repo, app.cipher, _context_for, lambda: build_dispatcher(clone_routers=True),
        main_bot_id=me.id, api_rps=cfg.api_rps, notify=_notify_owner,
    )
    await app.multibots.start_all()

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
        if app.multibots is not None:
            try:
                await app.multibots.stop_all()
            except Exception:  # noqa: BLE001
                log.exception("Остановка персональных ботов")
        await app.tidy.close()
        if app.speech is not None:
            await app.speech.close()
        if app.vision is not None:
            await app.vision.close()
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
