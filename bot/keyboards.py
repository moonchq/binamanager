"""Inline-клавиатуры. Формат callback_data:
cap:<captcha_id>:<i>      — ответ на CAPTCHA
pn:<gid>                  — открыть панель группы
pa:<gid>:<action>         — действие панели
pd:<gid>:<resource_id>    — удалить ресурс"""

from __future__ import annotations

from typing import Iterable, Sequence

from aiogram.types import InlineKeyboardButton as Btn
from aiogram.types import InlineKeyboardMarkup

from .models import Group, Resource


def _kb(rows: list[list[Btn]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=rows)


def resources(items: Iterable[Resource]) -> InlineKeyboardMarkup:
    return _kb([[Btn(text=f"📢 {r.title}"[:60], url=r.url, style="primary")] for r in items])


def start_link(bot_username: str, payload: str, text: str = "🛡 Пройти проверку") -> InlineKeyboardMarkup:
    return _kb([[Btn(text=text, url=f"https://t.me/{bot_username}?start={payload}", style="primary")]])


def captcha(captcha_id: str, options: Sequence[str]) -> InlineKeyboardMarkup:
    buttons = [Btn(text=o, callback_data=f"cap:{captcha_id}:{i}") for i, o in enumerate(options)]
    return _kb([buttons[:3], buttons[3:]])


def panel(group: Group) -> InlineKeyboardMarkup:
    g = group.chat_id
    sub = ("✅ Подписка: вкл", "success") if group.sub_enabled else ("⛔ Подписка: выкл", "danger")
    flood = ("✅ Антифлуд: вкл", "success") if group.flood_enabled else ("⛔ Антифлуд: выкл", "danger")
    return _kb(
        [
            [Btn(text="➕ Добавить ресурс", callback_data=f"pa:{g}:add"),
             Btn(text="➖ Удалить ресурс", callback_data=f"pa:{g}:del")],
            [Btn(text="📋 Список ресурсов", callback_data=f"pa:{g}:list")],
            [Btn(text=sub[0], callback_data=f"pa:{g}:tsub", style=sub[1]),
             Btn(text=flood[0], callback_data=f"pa:{g}:tflood", style=flood[1])],
            [Btn(text="🛡 Порог CAPTCHA", callback_data=f"pa:{g}:cth"),
             Btn(text="🔇 Мут", callback_data=f"pa:{g}:mute")],
            [Btn(text="👤 Добавить доверенного", callback_data=f"pa:{g}:trust")],
        ]
    )


def delete_resources(group_id: int, items: Sequence[Resource]) -> InlineKeyboardMarkup:
    rows = [[Btn(text=f"🗑 {r.title}"[:60], callback_data=f"pd:{group_id}:{r.id}", style="danger")] for r in items]
    rows.append([Btn(text="← Назад", callback_data=f"pn:{group_id}")])
    return _kb(rows)


def back(group_id: int) -> InlineKeyboardMarkup:
    return _kb([[Btn(text="← Назад", callback_data=f"pn:{group_id}")]])


def groups(items: Sequence[Group]) -> InlineKeyboardMarkup:
    return _kb([[Btn(text=g.title[:60] or str(g.chat_id), callback_data=f"pn:{g.chat_id}")] for g in items])
