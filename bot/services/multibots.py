"""Рантайм нескольких Telegram-ботов в одном процессе Bina.

Один и тот же код и обработчики, но у каждого персонального бота свой токен,
свой шлюз и свой контекст. Данные разделяются по owner_bot_id группы, поэтому
боты не вмешиваются в чужие группы. Ошибка запуска одного бота не роняет
основного: она логируется, сохраняется в журнале и уходит владельцу бота.

Надёжность:
* перед polling webhook удаляется (Telegram не разрешает getUpdates при активном
  webhook);
* временные сбои (сеть, 429, 5xx, конфликт webhook) перезапускаются с
  экспоненциальной паузой, число перезапусков сохраняется в БД;
* неверный токен/Forbidden — фатальная остановка без бесконечного цикла;
* остановка и удаление корректно отменяют задачу, закрывают сессию и tidy;
* токены никогда не попадают в логи, уведомления и журнал ошибок.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..context import AppContext

import asyncio
import contextlib
import logging
import re
import socket
import ssl
import time
from dataclasses import dataclass

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramConflictError,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramRetryAfter,
    TelegramServerError,
    TelegramUnauthorizedError,
)
from aiogram.methods import GetUpdates
from sqlalchemy.exc import SQLAlchemyError

from .. import texts
from ..telegram_gateway import AiogramGateway, RateLimitMiddleware
from .bot_plans import DAY, EXPIRED, entitled

log = logging.getLogger(__name__)
REMINDER_RETRY_ERRORS = (TelegramNetworkError, TelegramServerError, TelegramRetryAfter, OSError)

_TOKEN_RE = re.compile(r"\d{5,}:[A-Za-z0-9_-]{10,}")
MAX_RUNNING_DEFAULT = 50
MAX_RESTART_BACKOFF = 60.0
INITIAL_RESTART_BACKOFF = 1.0
POLLING_TIMEOUT = 10
POLLING_REQUEST_TIMEOUT = POLLING_TIMEOUT + 20
MAX_CONCURRENT_UPDATES = 100
# Короткий сбой Telegram (обычно 5xx длиной в несколько секунд) не должен
# выглядеть как «бот перезапускается»: владелец получает уведомление только
# если связь не восстановилась дольше этого порога.
TRANSIENT_ALERT_AFTER = 30.0


class PersonalBotSession(AiohttpSession):
    """Отдельное соединение для опроса. Сброс DNS и пула не прерывает отправку сообщений."""

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.polling = AiohttpSession(limit=1, **kwargs)

    async def make_request(self, bot, method, timeout=None):
        if not isinstance(method, GetUpdates):
            return await super().make_request(bot, method, timeout=timeout)
        try:
            return await self.polling.make_request(bot, method, timeout=timeout)
        except (TelegramNetworkError, OSError):
            # aiogram создаст новый коннектор до повтора в RateLimitMiddleware.
            await self.polling.close()
            raise

    async def close(self) -> None:
        try:
            await self.polling.close()
        finally:
            await super().close()


def _retry_delay(attempt: int, error: Exception) -> float:
    if isinstance(error, TelegramRetryAfter):
        return max(1.0, float(error.retry_after) + 1.0)
    # Ограничиваем степень до вычисления, даже если сеть недоступна сутками.
    return min(MAX_RESTART_BACKOFF, INITIAL_RESTART_BACKOFF * 2 ** min(attempt - 1, 30))


def safe_error(exc: object) -> str:
    """Человекочитаемая ошибка без токенов и секретов (для логов/БД/чата)."""
    if isinstance(exc, (TelegramNetworkError, OSError)):
        cause = getattr(exc, "original", None) or exc
        reason = getattr(cause, "os_error", cause)
        if isinstance(reason, TimeoutError) or "Request timeout error" in str(exc):
            return "Telegram не ответил вовремя"
        if isinstance(reason, socket.gaierror):
            return "не удалось определить адрес Telegram (DNS)"
        if isinstance(reason, ssl.SSLError):
            return "не удалось установить защищённое соединение с Telegram"
        return "ошибка соединения с Telegram"
    text = type(exc).__name__
    if isinstance(exc, str):
        text = exc
    elif _TOKEN_RE.search(str(exc)):
        text += " ***"
    elif isinstance(exc, TelegramServerError) and "Bad Gateway" in str(exc):
        text += " Bad Gateway"
    text = re.sub(r"\w+(?:\+\w+)?://[^\s]+", "***", text)
    text = _TOKEN_RE.sub("***", text)
    return text[:500]


@dataclass
class RunningBot:
    task: asyncio.Task
    bot: Bot
    app: AppContext
    owner_id: int
    username: str


class MultiBotManager:
    def __init__(
        self,
        repo,
        cipher,
        context_factory,
        dispatcher_factory,
        main_bot_id: int | None = None,
        api_rps: float = 25.0,
        notify=None,
        max_running_bots: int = MAX_RUNNING_DEFAULT,
    ) -> None:
        self.repo = repo
        self.cipher = cipher
        self._context_factory = context_factory
        self._dispatcher_factory = dispatcher_factory
        self.main_bot_id = main_bot_id
        self.api_rps = api_rps
        self._notify_fn = notify
        self.max_running_bots = max(1, int(max_running_bots))
        self._running: dict[int, RunningBot] = {}
        self._lock = asyncio.Lock()

    def by_telegram_id(self, telegram_id: int) -> Bot | None:
        for entry in self._running.values():
            if not entry.task.done() and entry.bot.id == telegram_id and self._entitled(entry):
                return entry.bot
        return None

    def running_ids(self) -> list[int]:
        return [bot_id for bot_id, entry in self._running.items() if not entry.task.done()]

    def is_running(self, bot_id: int) -> bool:
        entry = self._running.get(bot_id)
        return entry is not None and not entry.task.done()

    def _entitled(self, entry: RunningBot) -> bool:
        until = getattr(entry.app, "personal_subscription_until", None)
        return until is None or entitled(until, self.repo.now())

    async def refresh_subscription(self, bot_id: int) -> None:
        async with self._lock:
            row = await self.repo.get_personal_bot(bot_id)
            active = bool(row and row.is_active and entitled(row.subscription_until, self.repo.now()))
            existing = self._running.get(bot_id)
            if row and existing and not existing.task.done():
                if existing.app is not None:
                    existing.app.personal_subscription_until = row.subscription_until
                if active:
                    return
        if active:
            await self.start_by_id(bot_id)

    async def expire_subscriptions(self) -> None:
        for bot_id, entry in tuple(self._running.items()):
            if self._entitled(entry):
                continue
            async with self._lock:
                if self._running.get(bot_id) is not entry:
                    continue
                row = await self.repo.get_personal_bot(bot_id)
                if row and entitled(row.subscription_until, self.repo.now()):
                    if entry.app is not None:
                        entry.app.personal_subscription_until = row.subscription_until
                    continue
                await self._stop_locked(bot_id)
            if row:
                await self._notify(row.owner_id, f"@{row.bot_username}: {EXPIRED}")

    async def remind_subscriptions(self) -> None:
        now = self.repo.now()
        for bot_id, until in await self.repo.due_subscription_reminders(now):
            days = (until - now + DAY - 1) // DAY
            bot = await self.repo.claim_subscription_reminder(bot_id, until, days)
            if bot is not None:
                try:
                    await self._notify(
                        bot.owner_id, texts.bot_subscription_reminder(bot.bot_username, days), retry_transient=True
                    )
                except REMINDER_RETRY_ERRORS:
                    await self.repo.retry_subscription_reminder(bot_id, until, days)
                    raise

    async def watch_subscriptions(self) -> None:
        next_reminder_check = 0.0
        while True:
            try:
                await self.expire_subscriptions()
                if time.monotonic() >= next_reminder_check:
                    next_reminder_check = time.monotonic() + 60
                    await self.remind_subscriptions()
            except (SQLAlchemyError, TelegramAPIError, OSError) as exc:
                log.warning("event=multibot_subscription_check_failed error_code=%s", type(exc).__name__)
            await asyncio.sleep(10)

    async def start_all(self) -> None:
        bots = [b for b in await self.repo.list_all_active_personal_bots()]
        for row in bots:
            try:
                await self.start_by_id(row.id)
            except Exception as e:  # noqa: BLE001 — один бот не должен ронять остальные
                err = safe_error(e)
                log.warning("Автозапуск бота %s не удался: %s", row.id, err)
                await self._record_error(row.id, "error", err, notify_user=row.owner_id)

    async def start_by_id(self, bot_id: int) -> bool:
        async with self._lock:
            row = await self.repo.get_personal_bot(bot_id)
            if row is None or not row.is_active or not entitled(row.subscription_until, self.repo.now()):
                return False
            existing = self._running.get(bot_id)
            if existing is not None:
                if not existing.task.done():
                    return True  # защита от двойного запуска
                # Задача уже завершилась (фатальная ошибка) — освобождаем ресурсы.
                self._running.pop(bot_id, None)
                await self._close(existing.bot, existing.app)

            if self.main_bot_id is not None and row.telegram_bot_id == self.main_bot_id:
                await self._record_error(
                    bot_id,
                    "error",
                    texts.MB_RT_MAIN_TOKEN,
                    notify_user=row.owner_id,
                )
                return False
            if self.cipher is None:
                await self._record_error(bot_id, "error", texts.MB_RT_NO_CIPHER, notify_user=row.owner_id)
                return False
            if len(self.running_ids()) >= self.max_running_bots:
                await self._record_error(
                    bot_id,
                    "error",
                    f"{texts.MB_RT_LIMIT_PREFIX} ({self.max_running_bots}).",
                    notify_user=row.owner_id,
                )
                return False
            try:
                token = self.cipher.decrypt(row.encrypted_token)
            except Exception:  # noqa: BLE001
                await self._record_error(
                    bot_id,
                    "error",
                    texts.MB_RT_TOKEN_DAMAGED,
                    notify_user=row.owner_id,
                )
                return False
            if not self.cipher.verify_fingerprint(token, row.bot_token_hash):
                await self._record_error(
                    bot_id,
                    "error",
                    texts.MB_RT_TOKEN_FINGERPRINT,
                    notify_user=row.owner_id,
                )
                return False

            bot = Bot(token, session=PersonalBotSession(), default=DefaultBotProperties(parse_mode="HTML"))
            bot.session.middleware(RateLimitMiddleware(self.api_rps))
            try:
                me = await bot.get_me()
            except Exception as e:  # noqa: BLE001
                await bot.session.close()
                err = safe_error(e)
                log.warning("Персональный бот %s (@%s): getMe %s", bot_id, row.bot_username, err)
                message = (
                    texts.MB_RT_TOKEN_REJECTED
                    if isinstance(e, TelegramUnauthorizedError)
                    else texts.MB_RT_TOKEN_UNREACHABLE
                )
                await self._record_error(bot_id, "error", f"{message} {err}", notify_user=row.owner_id)
                return False

            # Защита от конфликта двух запущенных копий одного Telegram-бота.
            if self.main_bot_id is not None and me.id == self.main_bot_id:
                await self._close(bot, None)
                await self._record_error(
                    bot_id,
                    "error",
                    texts.MB_RT_MAIN_OWNER,
                    notify_user=row.owner_id,
                )
                return False
            for other_id, entry in self._running.items():
                if other_id == bot_id or entry.task.done():
                    continue
                if getattr(entry.app, "gw", None) is not None and entry.app.gw.bot_id == me.id:
                    await self._close(bot, None)
                    await self._record_error(
                        bot_id,
                        "error",
                        texts.MB_RT_ALREADY_RUNNING,
                        notify_user=row.owner_id,
                    )
                    return False

            # Telegram не даёт getUpdates, пока активен webhook. Убираем его
            # до первого запуска (повторно сбрасываем при перезапуске).
            try:
                await bot.delete_webhook(drop_pending_updates=False)
            except Exception as e:  # noqa: BLE001
                await bot.session.close()
                err = safe_error(e)
                await self._record_error(
                    bot_id, "error", f"{texts.MB_RT_WEBHOOK_FAILED}{err}", notify_user=row.owner_id
                )
                return False

            try:
                await bot.set_my_settings(can_communicate_with_bots=True)
            except (TelegramAPIError, OSError, RuntimeError, ValueError, AttributeError) as exc:
                log.warning("Bot-to-Bot %s: %s, проверьте @BotFather", me.id, type(exc).__name__)

            gw = AiogramGateway(bot, me.id, me.username or "")
            try:
                app = self._context_factory(gw)
            except Exception as e:  # noqa: BLE001
                await bot.session.close()
                err = safe_error(e)
                await self._record_error(
                    bot_id, "error", f"{texts.MB_RT_CONTEXT_FAILED}{err}", notify_user=row.owner_id
                )
                return False
            if app is not None:
                app.main_bot_id = self.main_bot_id
                app.multibots = self
                app.cipher = self.cipher
                app.personal_subscription_until = row.subscription_until
            try:
                dp: Dispatcher = self._dispatcher_factory()
                allowed = dp.resolve_used_update_types() if dp is not None else []
            except Exception as e:  # noqa: BLE001
                await self._close(bot, app)
                err = safe_error(e)
                await self._record_error(
                    bot_id, "error", f"{texts.MB_RT_DISPATCHER_FAILED}{err}", notify_user=row.owner_id
                )
                return False

            try:
                await self.repo.set_bot_runtime(bot_id, "starting")
                await self.repo.set_bot_runtime(bot_id, "running", started=True)
            except Exception as exc:  # noqa: BLE001
                log.warning("event=secondary_operation_failed error_code=%s", type(exc).__name__)
            task = asyncio.create_task(
                self._supervise(bot, dp, app, allowed, row.id, row.owner_id, row.bot_username, me.id),
                name=f"personal-bot-{bot_id}",
            )
            self._running[bot_id] = RunningBot(
                task=task,
                bot=bot,
                app=app,
                owner_id=row.owner_id,
                username=row.bot_username,
            )
            log.info("Запущен персональный бот %s (@%s), updates: %s", bot_id, me.username, ", ".join(allowed))
            return True

    async def stop_by_id(self, bot_id: int) -> None:
        async with self._lock:
            await self._stop_locked(bot_id)

    async def _stop_locked(self, bot_id: int) -> None:
        running = self._running.pop(bot_id, None)
        if running is None:
            return
        was_done = running.task.done()
        running.task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await running.task
        await self._close(running.bot, running.app)
        if not was_done:
            with contextlib.suppress(Exception):
                await self.repo.set_bot_runtime(bot_id, "stopped", stopped=True)
        log.info("Персональный бот %s остановлен", bot_id)

    async def stop_all(self) -> None:
        for bot_id in list(self._running):
            await self.stop_by_id(bot_id)

    async def _supervise(
        self, bot: Bot, dp: Dispatcher, app, allowed, bot_id: int, owner_id: int, username: str, telegram_id: int
    ) -> None:
        attempt = 0
        try:
            while True:
                try:
                    if attempt:
                        # Перед каждым перезапуском ещё раз снимаем webhook.
                        await bot.delete_webhook(drop_pending_updates=False)
                        with contextlib.suppress(Exception):
                            await self.repo.set_bot_runtime(bot_id, "running", started=True)
                    await self._poll_loop(
                        bot,
                        dp,
                        app,
                        allowed,
                        bot_id=bot_id,
                        owner_id=owner_id,
                        username=username,
                    )
                    await self.repo.set_bot_runtime(bot_id, "stopped", stopped=True)
                    return
                except asyncio.CancelledError:
                    raise
                except TelegramUnauthorizedError as e:
                    await self._fail(bot_id, owner_id, username, texts.MB_RT_UNAUTHORIZED, e)
                    return
                except TelegramForbiddenError as e:
                    await self._fail(bot_id, owner_id, username, texts.MB_RT_FORBIDDEN, e)
                    return
                except (
                    TimeoutError,
                    TelegramRetryAfter,
                    TelegramConflictError,
                    TelegramNetworkError,
                    TelegramServerError,
                    OSError,
                ) as e:
                    attempt += 1
                    delay = _retry_delay(attempt, e)
                    if isinstance(e, TelegramRetryAfter):
                        err = f"{texts.MB_RT_WAIT_PREFIX}{e.retry_after}{texts.MB_RT_WAIT_SUFFIX}"
                    elif isinstance(e, TelegramConflictError):
                        err = texts.MB_RT_CONFLICT
                    else:
                        err = safe_error(e)
                    log.warning(
                        "Персональный бот %s (@%s): временный сбой (%s), перезапуск через %.0f с (попытка %s)",
                        bot_id,
                        username,
                        err,
                        delay,
                        attempt,
                    )
                    await self._record_error(
                        bot_id,
                        "restarting",
                        err,
                        notify_user=owner_id,
                        increment_restart=True,
                    )
                    await self._notify(
                        owner_id,
                        f"{texts.MB_RT_NOTIFY_PREFIX}{username} {texts.MB_RT_TEMP_DOWN}{err}",
                    )
                    await asyncio.sleep(delay)
                except Exception as e:  # noqa: BLE001 — неожиданная ошибка: не крутим цикл
                    await self._fail(bot_id, owner_id, username, texts.MB_RT_STOPPED_ERROR, e)
                    return
        except asyncio.CancelledError:
            with contextlib.suppress(Exception):
                await self.repo.set_bot_runtime(bot_id, "stopped", stopped=True)
            raise

    async def _poll_loop(
        self,
        bot: Bot,
        dp: Dispatcher,
        app,
        allowed,
        *,
        bot_id: int | None = None,
        owner_id: int | None = None,
        username: str = "",
    ) -> None:
        """Long-polling с явной обработкой ошибок.

        Временные сбои Telegram (5xx/сеть/таймаут/429) пережидаем внутри цикла
        с экспоненциальной паузой: короткий сбой не перезапускает бота и не
        шлёт владельцу ложное «недоступен». Если сбой затянулся дольше
        TRANSIENT_ALERT_AFTER, один раз пишем в журнал и уведомляем владельца;
        после восстановления статус снова «running», ошибка очищается.

        Одновременно обрабатывается не больше MAX_CONCURRENT_UPDATES задач;
        слот освобождается сразу после завершения обработки, а не после
        следующего getUpdates (иначе после N обновлений цикл вставал навсегда).
        """
        offset: int | None = None
        pending: set[asyncio.Task] = set()
        transient_failures = 0
        outage_started: float | None = None
        outage_alerted = False

        async def handle(update) -> None:
            try:
                await dp.feed_update(bot, update, app=app)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("Ошибка обработки обновления персонального бота")

        try:
            while True:
                try:
                    updates = await bot.get_updates(
                        offset=offset,
                        timeout=POLLING_TIMEOUT,
                        allowed_updates=allowed,
                        request_timeout=POLLING_REQUEST_TIMEOUT,
                    )
                except (TimeoutError, TelegramRetryAfter, TelegramNetworkError, TelegramServerError, OSError) as e:
                    now = time.monotonic()
                    if outage_started is None:
                        outage_started = now
                    if isinstance(e, TelegramRetryAfter):
                        err = f"{texts.MB_RT_WAIT_PREFIX}{e.retry_after}{texts.MB_RT_WAIT_SUFFIX}"
                    else:
                        transient_failures += 1
                        err = safe_error(e)
                    delay = _retry_delay(transient_failures, e)
                    log.warning(
                        "Персональный бот %s (@%s): временный сбой опроса (%s), повтор через %.0f с",
                        bot_id,
                        username,
                        err,
                        delay,
                    )
                    if bot_id is not None and not outage_alerted and now - outage_started >= TRANSIENT_ALERT_AFTER:
                        outage_alerted = True
                        await self._record_error(bot_id, "restarting", err, notify_user=owner_id)
                        if owner_id is not None:
                            await self._notify(
                                owner_id,
                                f"{texts.MB_RT_NOTIFY_PREFIX}{username} {texts.MB_RT_TEMP_DOWN_LONG}{err}"
                                f"{texts.MB_RT_RECONNECTING}",
                            )
                    await asyncio.sleep(delay)
                    continue

                if outage_started is not None:
                    outage_started = None
                    outage_alerted = False
                    transient_failures = 0
                    log.info("Персональный бот %s (@%s): связь с Telegram восстановлена", bot_id, username)
                    if bot_id is not None:
                        with contextlib.suppress(Exception):
                            await self.repo.set_bot_runtime(bot_id, "running", clear_error=True)

                for update in updates or ():
                    while len(pending) >= MAX_CONCURRENT_UPDATES:
                        done, _ = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
                        pending.difference_update(done)
                    offset = update.update_id + 1
                    task = asyncio.create_task(handle(update))
                    pending.add(task)
                    task.add_done_callback(pending.discard)
        finally:
            for task in list(pending):
                task.cancel()
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)

    async def _fail(self, bot_id: int, owner_id: int, username: str, message: str, exc: Exception) -> None:
        err = f"{message} {safe_error(exc)}"
        log.error("Персональный бот %s (@%s): %s", bot_id, username, err)
        await self._record_error(bot_id, "error", err, notify_user=owner_id)
        await self._notify(owner_id, f"{texts.MB_RT_NOTIFY_PREFIX}{username}: {message}")

    async def _record_error(
        self, bot_id: int, status: str, error: str, notify_user: int | None = None, increment_restart: bool = False
    ) -> None:
        error = error[:1000]
        try:
            await self.repo.add_bot_error(bot_id, error)
        except Exception as exc:  # noqa: BLE001
            log.warning("event=secondary_operation_failed error_code=%s", type(exc).__name__)
        try:
            await self.repo.set_bot_runtime(bot_id, status, error=error, increment_restart=increment_restart)
        except Exception as exc:  # noqa: BLE001
            log.warning("event=secondary_operation_failed error_code=%s", type(exc).__name__)

    async def _close(self, bot: Bot, app) -> None:
        if app is not None:
            tidy = getattr(app, "tidy", None)
            if tidy is not None:
                with contextlib.suppress(Exception):
                    await tidy.close()
        with contextlib.suppress(Exception):
            await bot.session.close()

    # ---------- вспомогательные операции для панели владельца ----------
    def _live(self, bot_id: int) -> RunningBot | None:
        entry = self._running.get(bot_id)
        if entry is None or entry.task.done():
            return None
        return entry

    async def get_profile(self, bot_id: int) -> dict[str, str] | None:
        entry = self._live(bot_id)
        if entry is None:
            return None
        try:
            name = await entry.bot.get_my_name()
            desc = await entry.bot.get_my_description()
            short = await entry.bot.get_my_short_description()
            return {
                "name": name.name or "",
                "description": desc.description or "",
                "short_description": short.short_description or "",
            }
        except Exception as e:  # noqa: BLE001
            await self._record_error(bot_id, "running", safe_error(e))
            return None

    async def apply_profile(self, bot_id: int, name: str, description: str, short_description: str) -> tuple[bool, str]:
        entry = self._live(bot_id)
        if entry is None:
            return False, texts.MB_RT_NOT_RUNNING
        try:
            await entry.bot.set_my_name(name=name[:64])
            await entry.bot.set_my_description(description=description[:512])
            await entry.bot.set_my_short_description(short_description=short_description[:120])
            return True, texts.MB_RT_PROFILE_UPDATED
        except Exception as e:  # noqa: BLE001
            err = safe_error(e)
            await self._record_error(bot_id, "running", err)
            return False, f"{texts.MB_RT_PROFILE_FAILED}{err}"

    async def _notify(self, owner_id: int, text: str, *, retry_transient: bool = False) -> None:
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
        except REMINDER_RETRY_ERRORS as exc:
            if retry_transient:
                raise
            log.info("Не удалось уведомить владельца %s: %s", owner_id, type(exc).__name__)
        except Exception as e:  # noqa: BLE001
            log.info("Не удалось уведомить владельца %s: %s", owner_id, type(e).__name__)
