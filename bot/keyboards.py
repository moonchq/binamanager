"""Клавиатуры.

Reply-клавиатуры (под полем ввода, только в личке):
  главное меню; выбор группы/канала/пользователя встроенным окном Telegram
  (request_chat / request_users) — без ввода @username и ID.

Inline callback_data:
  cap:<captcha_id>:<i>           ответ на CAPTCHA
  gs:<gid>                       подключить группу (кнопка в самой группе)
  pg                             список моих групп
  pn:<gid>                       открыть панель группы
  pa:<gid>:<action>              действие панели
  pd:<gid>:<resource_id>         удалить ресурс
  pv:<gid>:<c|m>:<a>:<b>         готовое значение порога (c — CAPTCHA, m — мут)"""

from __future__ import annotations

from typing import Iterable, Sequence

from aiogram.types import ChatAdministratorRights, KeyboardButton, KeyboardButtonRequestChat, KeyboardButtonRequestUsers
from aiogram.types import InlineKeyboardButton as Btn
from aiogram.types import InlineKeyboardMarkup, ReplyKeyboardMarkup

from .models import Group, Resource

# ---------- подписи кнопок главного меню ----------
BTN_GROUPS = "⚙️ Мои группы"
BTN_STATUS = "📊 Статус"
BTN_CONNECT = "➕ Подключить группу"
BTN_HELP = "ℹ️ Помощь"
BTN_CANCEL = "❌ Отмена"
BTN_PICK_CHANNEL = "📢 Выбрать канал"
BTN_PICK_GROUP = "👥 Выбрать группу"
BTN_PICK_USER = "👤 Выбрать пользователя"

# request_id для request_chat / request_users
REQ_CONNECT_GROUP = 1
REQ_RES_CHANNEL = 2
REQ_RES_GROUP = 3
REQ_TRUSTED = 4

# Права, которые просит ссылка «Добавить в группу».
STARTGROUP_RIGHTS = "delete_messages+restrict_members+invite_users"


def _rights(**enabled: bool) -> ChatAdministratorRights:
    base = dict(
        is_anonymous=False, can_manage_chat=False, can_delete_messages=False, can_manage_video_chats=False,
        can_restrict_members=False, can_promote_members=False, can_change_info=False, can_invite_users=False,
        can_post_stories=False, can_edit_stories=False, can_delete_stories=False, can_send_welcome_messages=False,
    )
    base.update(enabled)
    return ChatAdministratorRights(**base)


# Бот в управляемой группе: удаление, ограничение, приглашения.
GROUP_RIGHTS = _rights(can_delete_messages=True, can_restrict_members=True, can_invite_users=True)
# Бот в обязательном ресурсе: администратор (нужно для проверки канала) + ссылки-приглашения.
RESOURCE_RIGHTS = _rights(can_invite_users=True)


def _reply(rows: list[list[KeyboardButton]], placeholder: str) -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=rows, resize_keyboard=True, is_persistent=True, input_field_placeholder=placeholder
    )


def main_menu() -> ReplyKeyboardMarkup:
    return _reply(
        [
            [KeyboardButton(text=BTN_GROUPS), KeyboardButton(text=BTN_STATUS)],
            [KeyboardButton(
                text=BTN_CONNECT,
                request_chat=KeyboardButtonRequestChat(
                    request_id=REQ_CONNECT_GROUP, chat_is_channel=False,
                    user_administrator_rights=GROUP_RIGHTS, bot_administrator_rights=GROUP_RIGHTS,
                    request_title=True,
                ),
            )],
            [KeyboardButton(text=BTN_HELP)],
        ],
        "Выберите действие",
    )


def pick_resource() -> ReplyKeyboardMarkup:
    return _reply(
        [
            [
                KeyboardButton(
                    text=BTN_PICK_CHANNEL,
                    request_chat=KeyboardButtonRequestChat(
                        request_id=REQ_RES_CHANNEL, chat_is_channel=True,
                        user_administrator_rights=RESOURCE_RIGHTS, bot_administrator_rights=RESOURCE_RIGHTS,
                        request_title=True, request_username=True,
                    ),
                ),
                KeyboardButton(
                    text=BTN_PICK_GROUP,
                    request_chat=KeyboardButtonRequestChat(
                        request_id=REQ_RES_GROUP, chat_is_channel=False,
                        user_administrator_rights=RESOURCE_RIGHTS, bot_administrator_rights=RESOURCE_RIGHTS,
                        request_title=True, request_username=True,
                    ),
                ),
            ],
            [KeyboardButton(text=BTN_CANCEL)],
        ],
        "Выберите канал или группу",
    )


def pick_trusted() -> ReplyKeyboardMarkup:
    return _reply(
        [
            [KeyboardButton(
                text=BTN_PICK_USER,
                request_users=KeyboardButtonRequestUsers(request_id=REQ_TRUSTED, user_is_bot=False, max_quantity=10),
            )],
            [KeyboardButton(text=BTN_CANCEL)],
        ],
        "Выберите пользователей",
    )


def cancel_only() -> ReplyKeyboardMarkup:
    return _reply([[KeyboardButton(text=BTN_CANCEL)]], "Введите значение")


# ---------- inline ----------
def _kb(rows: list[list[Btn]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=rows)


def add_to_group_url(bot_username: str) -> str:
    return f"https://t.me/{bot_username}?startgroup=setup&admin={STARTGROUP_RIGHTS}"


def resources(items: Iterable[Resource]) -> InlineKeyboardMarkup:
    return _kb([[Btn(text=f"📢 {r.title}"[:60], url=r.url, style="primary")] for r in items])


def start_link(bot_username: str, payload: str, text: str = "🛡 Пройти проверку") -> InlineKeyboardMarkup:
    return _kb([[Btn(text=text, url=f"https://t.me/{bot_username}?start={payload}", style="primary")]])


def open_settings(bot_username: str) -> InlineKeyboardMarkup:
    return start_link(bot_username, "setup", "⚙️ Открыть настройки")


def group_connect(group_id: int) -> InlineKeyboardMarkup:
    return _kb([[Btn(text="🛡 Подключить защиту", callback_data=f"gs:{group_id}", style="success")]])


def captcha(captcha_id: str, options: Sequence[str]) -> InlineKeyboardMarkup:
    buttons = [Btn(text=o, callback_data=f"cap:{captcha_id}:{i}") for i, o in enumerate(options)]
    return _kb([buttons[:3], buttons[3:]])


def panel(group: Group) -> InlineKeyboardMarkup:
    g = group.chat_id
    sub = ("✅ Подписка", "success") if group.sub_enabled else ("⛔ Подписка", "danger")
    flood = ("✅ Антифлуд", "success") if group.flood_enabled else ("⛔ Антифлуд", "danger")
    return _kb(
        [
            [Btn(text="➕ Добавить ресурс", callback_data=f"pa:{g}:add", style="primary"),
             Btn(text="➖ Удалить", callback_data=f"pa:{g}:del")],
            [Btn(text="📋 Ресурсы", callback_data=f"pa:{g}:list"),
             Btn(text="📊 Статус", callback_data=f"pa:{g}:status")],
            [Btn(text=sub[0], callback_data=f"pa:{g}:tsub", style=sub[1]),
             Btn(text=flood[0], callback_data=f"pa:{g}:tflood", style=flood[1])],
            [Btn(text="🛡 Порог CAPTCHA", callback_data=f"pa:{g}:cth"),
             Btn(text="🔇 Мут", callback_data=f"pa:{g}:mute")],
            [Btn(text="👤 Доверенные", callback_data=f"pa:{g}:trust")],
            [Btn(text="← Мои группы", callback_data="pg")],
        ]
    )


def captcha_presets(group_id: int) -> InlineKeyboardMarkup:
    g = group_id
    return _kb(
        [
            [Btn(text="🟢 Мягко · 12 за 10 с", callback_data=f"pv:{g}:c:12:10")],
            [Btn(text="🟡 Обычно · 8 за 10 с", callback_data=f"pv:{g}:c:8:10")],
            [Btn(text="🔴 Строго · 5 за 10 с", callback_data=f"pv:{g}:c:5:10")],
            [Btn(text="← Назад", callback_data=f"pn:{g}")],
        ]
    )


def mute_presets(group: Group) -> InlineKeyboardMarkup:
    g = group.chat_id
    n = max(group.mute_threshold, group.captcha_threshold + 1)
    rows = [
        [Btn(text="10 мин", callback_data=f"pv:{g}:m:{n}:10"),
         Btn(text="30 мин", callback_data=f"pv:{g}:m:{n}:30")],
        [Btn(text="1 час", callback_data=f"pv:{g}:m:{n}:60"),
         Btn(text="1 день", callback_data=f"pv:{g}:m:{n}:1440")],
        [Btn(text="← Назад", callback_data=f"pn:{g}")],
    ]
    return _kb(rows)


def delete_resources(group_id: int, items: Sequence[Resource]) -> InlineKeyboardMarkup:
    rows = [[Btn(text=f"🗑 {r.title}"[:60], callback_data=f"pd:{group_id}:{r.id}", style="danger")] for r in items]
    rows.append([Btn(text="← Назад", callback_data=f"pn:{group_id}")])
    return _kb(rows)


def back(group_id: int) -> InlineKeyboardMarkup:
    return _kb([[Btn(text="← Назад", callback_data=f"pn:{group_id}")]])


def groups(items: Sequence[Group]) -> InlineKeyboardMarkup:
    return _kb([[Btn(text=f"🛡 {g.title}"[:60] or str(g.chat_id), callback_data=f"pn:{g.chat_id}")] for g in items])
