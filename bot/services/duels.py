"""Rich Message дуэли и доставка изменений из сохранённого состояния."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.types import InlineKeyboardMarkup
from sqlalchemy.exc import SQLAlchemyError

from .. import keyboards as kb
from ..duel_emojis import KEY, DuelIcons
from ..duel_store import DuelStore
from ..models import Duel
from ..rich import edit_html, mention, send_html

log = logging.getLogger(__name__)


def duel_view(row: Duel, icons: DuelIcons) -> tuple[str, InlineKeyboardMarkup]:
    players = (mention(row.first_id, row.first_name), mention(row.second_id, row.second_name))
    first, second = players
    turn, other = players[row.turn], players[1 - row.turn]
    controls = []

    def data(action: str) -> str:
        return f"duel:{row.id}:{row.revision}:{action}"

    def button(icon: str, label: str, action: str, **kwargs):
        return kb._btn(*icons.button(icon, label), callback_data=data(action), **kwargs)

    lines = [f"<h4>{icons.text('duel')} Дуэль-рулетка</h4>"]
    if row.automatic:
        lines.append(f"<p>{icons.text('clock')} Время вышло! Револьвер стреляет сам</p>")
    if row.status == "invite":
        lines.append(f"<p>{icons.text('challenge')} {first} вызывает {second} на дуэль!</p>")
        lines.append("<footer>На ответ 2 минуты</footer>")
        controls = [
            [
                button("accept", "Принять", "accept", style="success"),
                button("reject", "Отказ", "reject", style="danger"),
            ]
        ]
    elif row.status == "active":
        if row.event == "spin":
            lines.append(f"<p>{icons.text('spin')} {turn} крутит барабан…</p>")
        if row.event == "miss":
            lines.append(f"<p>{icons.text('miss')} Щёлк… {other} цел</p>")
        lines.append(f"<p>{icons.text('turn')} Ход: {turn}</p>")
        buttons = []
        if not (row.spins & (1 << row.turn)):
            buttons.append(button("spin", "Крутить", "spin"))
        buttons.append(button("blast", "Стрелять", "shoot", style="danger"))
        controls = [buttons]
    elif row.status == "finished":
        lines.append(f"<p>{icons.text('blast')} Бах! {turn} проиграл. {icons.text('win')} Победил {other}</p>")
        controls = [[button("rematch", "Реванш", "rematch")]]
    elif row.event == "expired":
        lines.append(f"<p>{icons.text('hourglass')} {second} не ответил, дуэль отменена</p>")
    elif row.event == "rejected":
        lines.append(f"<p>{icons.text('flag')} {second} отказался</p>")
    else:
        lines.append("<p>⚠️ Для дуэли не хватило Luna</p>")
    if row.stake:
        if row.status == "finished":
            lines.append(f"<p>{icons.text('win')} Приз · <b>{row.stake * 2} Luna</b></p>")
        elif row.status in ("invite", "active"):
            lines.append(f"<p>Ставка · <b>{row.stake} Luna</b> с игрока</p>")
    return "".join(lines), kb._kb(controls)


class DuelService:
    def __init__(self, store: DuelStore, read_config: Callable[[str], Awaitable[str | None]]) -> None:
        self.store = store
        self.read_config = read_config
        self._locks = tuple(asyncio.Lock() for _ in range(64))

    async def icons(self) -> DuelIcons:
        return DuelIcons(await self.read_config(KEY))

    @staticmethod
    async def _retire(bot: Bot, gid: int, mid: int) -> None:
        try:
            await bot.edit_message_reply_markup(chat_id=gid, message_id=mid, reply_markup=None)
        except TelegramBadRequest as exc:
            detail = exc.message.lower()
            if "message is not modified" not in detail and "message to edit not found" not in detail:
                raise

    async def render(self, duel_id: str, bot: Bot) -> None:
        async with self._locks[int(duel_id[-4:], 16) % len(self._locks)]:
            row = await self.store.get(duel_id)
            if not row or row.bot_id != bot.id or not row.message_id or row.render_after is None:
                return
            text, markup = duel_view(row, await self.icons())
            retry = None
            try:
                async with asyncio.timeout(12):
                    if row.new_screen:
                        await self._retire(bot, row.group_id, row.message_id)
                        sent = await send_html(bot, row.group_id, text, markup, thread_id=row.thread_id)
                        if not await self.store.replace_screen(row.id, row.revision, sent.message_id):
                            await self._retire(bot, row.group_id, sent.message_id)
                        return
                    await edit_html(bot, row.group_id, row.message_id, text, markup)
            except TelegramRetryAfter as exc:
                retry = max(1, exc.retry_after)
            except TelegramBadRequest as exc:
                if "message is not modified" not in exc.message.lower():
                    await self.store.abandon(row.id, row.group_id, row.revision)
                    return
            except TelegramForbiddenError:
                await self.store.abandon(row.id, row.group_id, row.revision)
                return
            except (TelegramAPIError, OSError, TimeoutError):
                retry = 5
            await self.store.render_result(row.id, row.revision, retry=retry)

    async def expire(self) -> None:
        for duel_id, gid, bid in await self.store.due():
            await self.store.move(duel_id, gid, bid, action="timeout")

    async def render_pending(self, lookup: Callable[[int], Bot | None]) -> None:
        updates = await self.store.pending()
        for start in range(0, len(updates), 8):
            async with asyncio.TaskGroup() as group:
                for duel_id, bid in updates[start : start + 8]:
                    bot = lookup(bid)
                    if bot:
                        group.create_task(self.render(duel_id, bot))
                    else:
                        row = await self.store.get(duel_id)
                        if row:
                            await self.store.render_result(duel_id, row.revision, retry=30)

    async def run(self, lookup: Callable[[int], Bot | None]) -> None:
        async def loop(operation: Callable[[], Awaitable[None]], name: str) -> None:
            while True:
                try:
                    await operation()
                except (SQLAlchemyError, OSError, ExceptionGroup) as exc:
                    log.warning("event=%s error=%s", name, type(exc).__name__)
                await asyncio.sleep(1)

        async with asyncio.TaskGroup() as group:
            group.create_task(loop(self.expire, "duel_timer_failed"))
            group.create_task(loop(lambda: self.render_pending(lookup), "duel_render_failed"))
