"""Чистота в чате: короткие служебные сообщения исчезают сами.

* transient — сообщение без клавиатуры («Сохранено», ошибка ввода, подсказка):
  удаляется через несколько секунд одноразовым таймером. Это не фоновая
  задача и не периодическая очистка: таймер создаётся событием и живёт
  секунды; при перезапуске бота несработавшие таймеры просто теряются.

* anchor — короткое сообщение, которое возвращает главное меню под полем
  ввода («Отменено», «Добавлено»). Удалять его по таймеру нельзя: Telegram
  прячет клавиатуру вместе с сообщением, которое её показало. Поэтому в
  чате держится только последнее такое сообщение — предыдущее удаляется,
  как только появляется новое.

* junk — сообщения, которые нужно убрать при следующем anchor
  (подсказка с кнопками выбора канала и т.п.)."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

from ..telegram_gateway import Gateway, Markup

log = logging.getLogger(__name__)

TRANSIENT_DELAY = 5.0  # секунд на экране
MAX_TIMERS = 10_000  # предохранитель от бесконечного роста


class Tidy:
    def __init__(
        self,
        gw: Gateway,
        delay: float = TRANSIENT_DELAY,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.gw = gw
        self.delay = delay
        self._sleep = sleep
        self._timers: dict[asyncio.Task, tuple[int, int]] = {}
        self._anchor: dict[int, int] = {}
        self._junk: dict[int, list[int]] = {}

    # ---------- таймер ----------
    def later(self, chat_id: int, message_id: int | None, delay: float | None = None) -> None:
        if message_id is None:
            return
        if len(self._timers) >= MAX_TIMERS:
            # Слишком много таймеров — удаляем сразу, без ожидания.
            asyncio.get_running_loop().create_task(self.gw.delete_message(chat_id, message_id))
            return
        task = asyncio.get_running_loop().create_task(self._run(chat_id, message_id, delay or self.delay))
        self._timers[task] = (chat_id, message_id)
        task.add_done_callback(self._timers.pop)

    async def _run(self, chat_id: int, message_id: int, delay: float) -> None:
        try:
            await self._sleep(delay)
        except asyncio.CancelledError:
            return
        await self.gw.delete_message(chat_id, message_id)

    async def transient(
        self, chat_id: int, text: str, keyboard: Markup | None = None, delay: float | None = None
    ) -> int | None:
        message_id = await self.gw.send_message(chat_id, text, keyboard)
        self.later(chat_id, message_id, delay)
        return message_id

    # ---------- главное меню ----------
    def junk(self, chat_id: int, message_id: int | None) -> None:
        if message_id is not None:
            self._junk.setdefault(chat_id, []).append(message_id)

    async def anchor(self, chat_id: int, text: str, keyboard: Markup) -> int | None:
        message_id = await self.gw.send_message(chat_id, text, keyboard)
        old = self._anchor.pop(chat_id, None)
        stale = self._junk.pop(chat_id, [])
        if old is not None:
            stale.append(old)
        for mid in stale:
            await self.gw.delete_message(chat_id, mid)
        if message_id is not None:
            self._anchor[chat_id] = message_id
        if len(self._anchor) > 100_000:
            self._anchor.clear()
        return message_id

    async def reset(self, chat_id: int) -> None:
        """Меню показано постоянным сообщением (приветствием): прежние
        служебные строки и подсказки больше не нужны."""
        stale = self._junk.pop(chat_id, [])
        old = self._anchor.pop(chat_id, None)
        if old is not None:
            stale.append(old)
        for mid in stale:
            await self.gw.delete_message(chat_id, mid)

    # ---------- для тестов и остановки ----------
    async def flush(self) -> None:
        """Выполнить отложенные удаления сейчас."""
        pending = list(self._timers.items())
        for task, (chat_id, message_id) in pending:
            task.cancel()
            await self.gw.delete_message(chat_id, message_id)

    async def close(self) -> None:
        for task in list(self._timers):
            task.cancel()
