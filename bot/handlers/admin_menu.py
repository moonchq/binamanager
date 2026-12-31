"""Админка группы: /settings.

В группе команда не показывает настройки всем участникам: администратор
получает приватную подсказку с кнопкой перехода в личку. В личке /settings
открывает панель группы или список групп.
"""

from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import Message

from .. import keyboards as kb
from .. import texts
from ..context import AppContext
from .common import admin_groups, can_configure, is_developer

log = logging.getLogger(__name__)
router = Router(name="admin_menu")

from ..commands import aliases_of

A_WORDS = {"settings", *aliases_of("settings")}


@router.message(Command("a"))
async def developer_entry(message: Message, app: AppContext) -> None:
    """Закрытая панель: owner ID, личка, основной бот."""
    if message.chat.type != "private" or message.from_user is None or not is_developer(app, message.from_user.id):
        if message.chat.type == "private":
            await app.tidy.transient(message.chat.id, texts.DEV_PANEL_ONLY_OWNER)
        elif message.chat.type in ("group", "supergroup"):
            await app.tidy.transient(message.chat.id, texts.DEV_PANEL_CLOSED_GROUP, delay=8)
        return
    from .owner_panel import open_owner_hub

    await open_owner_hub(app, message.chat.id, message.from_user.id, message.from_user.full_name)


def _a_filter(text: str) -> bool:
    if not isinstance(text, str) or not text.strip():
        return False
    head = text.strip().lower().split()[0].lstrip("/!.")
    if "@" in head:  # /a@bot проверяет Command, чужие упоминания не трогаем
        return False
    return head in A_WORDS


@router.message(Command("settings"))
@router.message(F.text.func(_a_filter))
async def open_admin_menu(message: Message, app: AppContext) -> None:
    if message.from_user is None or message.sender_chat is not None:
        return
    if message.chat.type in ("group", "supergroup"):
        await _from_group(message, app)
        return
    if message.chat.type != "private":
        return
    await _from_private(message, app)


async def _from_group(message: Message, app: AppContext) -> None:
    if message.from_user is None:
        return
    chat_id = message.chat.id
    uid = message.from_user.id
    group = await app.repo.get_group(chat_id)
    if group is None:
        await app.tidy.transient(chat_id, texts.A_NOT_CONNECTED, delay=10)
        return
    if not await can_configure(app, chat_id, uid):
        await app.tidy.transient(chat_id, texts.NOT_SETTINGS_SHORT, delay=10)
        return
    text = texts.A_OPEN_PANEL(group.title)
    markup = kb.open_group_panel(app.bot_username, chat_id)
    # В группе — приватная подсказка; если Telegram её не принял, короткая
    # обычная с той же кнопкой (ссылка всё равно работает только для админа).
    if not await app.gw.send_ephemeral(chat_id, uid, text, markup):
        await app.tidy.transient(chat_id, text, markup, delay=15)
    log.info("/settings в группе %s от %s", chat_id, uid)


async def _from_private(message: Message, app: AppContext) -> None:
    # /settings — только пользовательская панель групп. Панель разработчика
    # открывается исключительно через /a в личке основного бота.
    if message.from_user is None:
        return
    groups = await admin_groups(app, message.from_user.id)
    if not groups:
        await app.tidy.anchor(message.chat.id, texts.NO_GROUPS, kb.connect_group())
        return
    if len(groups) == 1:
        from .private import send_panel

        await send_panel(app, message.chat.id, groups[0].chat_id)
        return
    await app.gw.send_message(message.chat.id, texts.choose_group(), kb.groups(groups, username=app.bot_username))
