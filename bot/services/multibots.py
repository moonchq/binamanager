"""Рантайм нескольких Telegram-ботов в одном процессе Bina.

Один и тот же код и обработчики, но у каждого персонального бота свой токен,
свой шлюз и свой контекст. Данные разделяются по owner_bot_id группы, поэтому
боты не вмешиваются в чужие группы. Ошибка запуска одного бота не роняет
основного: она логируется и уходит владельцу бота.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from dataclasses import dataclass

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties

from ..telegram_gateway import AiogramGateway, RateLimitMiddleware

log = logging.getLogger(__name__)


@dataclass
class RunningBot:
    task: asyncio.Task
    bot: Bot
    app: object


class MultiBotManager:
    def __init__(self, repo, cipher, context_factory, dispatcher_factory,
                 main_bot_id: int | None = None, api_rps: float = 25.0, notify=None) -> None:
        self.repo = repo
        self.cipher = cipher
        self._context_factory = context_factory
        self._dispatcher_factory = dispatcher_factory
        self.main_bot_id = main_bot_id
        self.api_rps = api_rps
        self._notify_fn = notify
        self._running: dict[int, RunningBot] = {}
        self._lock = asyncio.Lock()

    def running_ids(self) -> list[int]:
        return list(self._running)

    async def start_all(self) -> None:
        async with self._lock:
            bots = [b for b in await self.repo.list_all_active_personal_bots()]
        for row in bots:
            try:
                await self.start_by_id(row.id)
            except Exception as e:  # noqa: BLE001 — один бот не должен ронять остальные
                log.warning("Автозапуск бота %s не удался: %s", row.id, type(e).__name__)
                await self._notify_owner(row.owner_id, row.bot_username,
                                         "не удалось запустить при старте сервиса")

    async def start_by_id(self, bot_id: int) -> bool:
        async with self._lock:
            if bot_id in self._running:
                return True
            row = await self.repo.get_personal_bot(bot_id)
            if row is None or not row.is_active:
                return False
            if self.cipher is None:
                log.warning("Персональный бот %s: нет ключа шифрования", bot_id)
                return False
            try:
                token = self.cipher.decrypt(row.encrypted_token)
            except Exception:  # noqa: BLE001
                log.warning("Персональный бот %s: токен не расшифровывается", bot_id)
                await self._notify(row.owner_id, "Токен бота повреждён или изменён ключ шифрования. "
                                                 "Удалите бота и добавьте заново.")
                return False
            if not self.cipher.verify_fingerprint(token, row.bot_token_hash):
                log.warning("Персональный бот %s: отпечаток токена не совпадает", bot_id)
                await self._notify(row.owner_id, "Токен бота не прошёл проверку отпечатка. "
                                                 "Удалите бота и добавьте заново.")
                return False

            bot = Bot(token, default=DefaultBotProperties(parse_mode="HTML"))
            bot.session.middleware(RateLimitMiddleware(self.api_rps))
            try:
                me = await bot.get_me()
            except Exception as e:  # noqa: BLE001
                await bot.session.close()
                log.warning("Персональный бот %s (@%s): getMe %s", bot_id, row.bot_username, type(e).__name__)
                await self._notify(row.owner_id, f"Бот @{row.bot_username} не запустился: Telegram отклонил токен.")
                return False

            gw = AiogramGateway(bot, me.id, me.username or "")
            app = self._context_factory(gw, row.owner_id)
            app.main_bot_id = self.main_bot_id
            app.multibots = self
            app.cipher = self.cipher
            dp: Dispatcher = self._dispatcher_factory()
            allowed = dp.resolve_used_update_types()
            task = asyncio.create_task(
                self._run(bot, dp, app, allowed, row.id, row.owner_id, row.bot_username),
                name=f"personal-bot-{bot_id}",
            )
            self._running[bot_id] = RunningBot(task=task, bot=bot, app=app)
            log.info("Запущен персональный бот %s (@%s), updates: %s",
                     bot_id, me.username, ", ".join(allowed))
            return True

    async def stop_by_id(self, bot_id: int) -> None:
        async with self._lock:
            running = self._running.pop(bot_id, None)
        if running is None:
            return
        running.task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await running.task
        await self._close(running.bot, running.app)
        log.info("Персональный бот %s остановлен", bot_id)

    async def stop_all(self) -> None:
        for bot_id in list(self._running):
            await self.stop_by_id(bot_id)

    async def _run(self, bot: Bot, dp: Dispatcher, app, allowed, bot_id: int,
                   owner_id: int, username: str) -> None:
        try:
            await dp.start_polling(bot, app=app, allowed_updates=allowed, tasks_concurrency_limit=100)
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            log.error("Персональный бот %s (@%s) остановился: %s", bot_id, username, type(e).__name__)
            await self._notify(owner_id, f"Бот @{username} остановился из-за ошибки. Проверьте токен и статус.")

    async def _close(self, bot: Bot, app) -> None:
        try:
            await app.tidy.close()
        except Exception:  # noqa: BLE001
            pass
        with contextlib.suppress(Exception):
            await bot.session.close()

    async def _notify(self, owner_id: int, text: str) -> None:
        if self._notify_fn is None:
            log.info("Уведомление владельцу %s: %s", owner_id, text)
            return
        try:
            started = await self.repo.has_started(owner_id)
        except Exception:  # noqa: BLE001
            started = False
        if not started:
            log.info("Уведомление владельцу %s: %s", owner_id, text)
            return
        try:
            await self._notify_fn(owner_id, text)
        except Exception as e:  # noqa: BLE001
            log.info("Не удалось уведомить владельца %s: %s", owner_id, type(e).__name__)

    async def _notify_owner(self, owner_id: int, username: str, error: str) -> None:
        log.warning("Персональный бот @%s владельца %s: %s", username, owner_id, error)
        await self._notify(owner_id, f"Бот @{username}: {error}.")
