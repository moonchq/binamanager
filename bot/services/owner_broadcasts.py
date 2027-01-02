"""Доставка сохранённых рассылок и отложенные задачи панели."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from sqlalchemy.exc import SQLAlchemyError

from ..context import AppContext
from .owner_access import cleanup_admins, is_panel_owner

log = logging.getLogger(__name__)
ZONE = ZoneInfo("Asia/Yekaterinburg")
REPEAT = {"нет": 0, "час": 3600, "день": 86400, "неделя": 604800}


def when_string(timestamp: int) -> str:
    return datetime.fromtimestamp(timestamp, ZONE).strftime("%d.%m.%Y %H:%M")


async def copy(bot: Bot, chat_id: int, source: int, ids: list[int], buttons: list[list[str]]) -> list[int]:
    if len(ids) > 1:
        return [row.message_id for row in await bot.copy_messages(chat_id, source, ids)]
    keyboard = (
        InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=title, url=url)] for title, url in buttons])
        if buttons
        else None
    )
    row = await bot.copy_message(chat_id, source, ids[0], reply_markup=keyboard)
    return [row.message_id]


async def send_next(app: AppContext, bot: Bot, owner: int) -> None:
    store = app.repo.owner
    row = await store.next_broadcast(owner, bot.id)
    if not row:
        return
    for _ in range(20):
        target = await store.claim_delivery(row)
        if not target:
            counts = await store.complete_broadcast(row)
            if counts is not None:
                await app.gw.send_message(
                    owner,
                    (
                        f"Рассылка <code>{row.id}</code> · запуск {row.cycle}\n"
                        f"Доставлено — {counts.get('sent', 0) + counts.get('unpinned', 0)} · частично — {counts.get('partial', 0)}\n"
                        f"Не доставлено — {counts.get('failed', 0)} · результат неизвестен — {counts.get('unknown', 0)}\n"
                        f"Без закрепления — {counts.get('unpinned', 0)}"
                    ),
                )
            return
        try:
            ids = await copy(bot, target.chat_id, owner, row.source_ids, row.buttons)
        except TelegramRetryAfter as exc:
            await store.delivery_result(target, "pending", [], 0)
            await asyncio.sleep(max(1, exc.retry_after))
            return
        except (TelegramBadRequest, TelegramForbiddenError):
            await store.delivery_result(target, "failed", [], 0)
        except (TelegramAPIError, OSError, TimeoutError):
            await store.delivery_result(target, "unknown", [], 0)
        else:
            status = "sent" if len(ids) == len(row.source_ids) else "partial" if ids else "failed"
            if row.pin and ids:
                try:
                    pinned = await bot.pin_chat_message(target.chat_id, ids[0], disable_notification=True)
                    if not pinned and status == "sent":
                        status = "unpinned"
                except TelegramRetryAfter as exc:
                    await store.delivery_result(
                        target, "unpinned" if status == "sent" else status, ids, row.delete_seconds
                    )
                    await asyncio.sleep(max(1, exc.retry_after))
                    return
                except (TelegramAPIError, OSError):
                    if status == "sent":
                        status = "unpinned"
            await store.delivery_result(target, status, ids, row.delete_seconds)
        await asyncio.sleep(0.1)


async def maintenance(app: AppContext, bot: Bot, owner: int) -> None:
    await app.repo.owner.reverse_luna()
    await cleanup_admins(app, bot)
    for row in await app.repo.owner.due_deletions(owner, bot.id):
        try:
            await bot.delete_messages(row.chat_id, row.message_ids)
        except TelegramRetryAfter as exc:
            await app.repo.owner.finish_delete(row, max(1, exc.retry_after))
            return
        except (TelegramBadRequest, TelegramForbiddenError):
            log.info("event=broadcast_delete_unavailable")
        except (TelegramAPIError, OSError):
            await app.repo.owner.finish_delete(row, 60)
            continue
        await app.repo.owner.finish_delete(row)


async def run(app: AppContext, bot: Bot) -> None:
    owner = app.panel_owner_id
    if not is_panel_owner(app, owner, bot.id):
        return
    while True:
        try:
            await app.repo.owner.recover_deliveries(owner, bot.id)
            break
        except (SQLAlchemyError, OSError) as exc:
            log.warning("event=broadcast_recovery_failed error=%s", type(exc).__name__)
            await asyncio.sleep(10)

    async def loop(operation, delay: int) -> None:
        while True:
            try:
                await operation(app, bot, owner)
            except (SQLAlchemyError, TelegramAPIError, OSError) as exc:
                log.warning("event=owner_jobs_failed error=%s", type(exc).__name__)
            await asyncio.sleep(delay)

    async with asyncio.TaskGroup() as group:
        group.create_task(loop(send_next, 2))
        group.create_task(loop(maintenance, 15))
