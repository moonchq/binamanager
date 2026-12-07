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
from .database import create_engine, make_sessionmaker
from .handlers import captcha, group, members, panel, private
from .repository import Repository
from .telegram_gateway import AiogramGateway, RateLimitMiddleware

log = logging.getLogger("bot")

# Команды оставлены для привычки, но всё доступно кнопками:
# в личке — главное меню под полем ввода, в группе — inline-кнопки.
PRIVATE_COMMANDS = [BotCommand(command="start", description="Главное меню")]
GROUP_COMMANDS = [
    BotCommand(command="setup", description="Подключить защиту"),
    BotCommand(command="status", description="Состояние защиты"),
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


def build_dispatcher() -> Dispatcher:
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_routers(group.router, private.router, panel.router, captcha.router, members.router)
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

    dp = build_dispatcher()
    allowed = dp.resolve_used_update_types()  # включает chat_member — без него Telegram его не пришлёт
    log.info("Бот @%s запущен, updates: %s", me.username, ", ".join(allowed))
    try:
        await dp.start_polling(bot, app=app, allowed_updates=allowed)
    finally:
        await bot.session.close()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
