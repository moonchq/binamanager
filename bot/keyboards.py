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
  pv:<gid>:<c|m|w>:<a>:<b>       готовое значение (c — CAPTCHA, m — мут, w — варны: лимит и минуты)
  rp:<gid>:<uid>:<mid>:<d|m|b|x> решение по жалобе"""

from __future__ import annotations

from typing import Iterable, Sequence

from aiogram.types import ChatAdministratorRights, KeyboardButton, KeyboardButtonRequestChat, KeyboardButtonRequestUsers
from aiogram.types import InlineKeyboardButton as Btn
from aiogram.types import InlineKeyboardMarkup, ReplyKeyboardMarkup

from . import emoji as ce
from .models import Group, Resource
from .services.moderation import format_duration

# ---------- подписи кнопок главного меню ----------
# Иконки — премиум-эмодзи через icon_custom_emoji_id, в тексте кнопки эмодзи нет.
BTN_GROUPS = "Мои группы"
BTN_STATUS = "Статус"
BTN_CONNECT = "Подключить группу"
BTN_HELP = "Помощь"
BTN_ADMIN = "Админ-меню"
BTN_CANCEL = "Отмена"
BTN_PICK_CHANNEL = "Выбрать канал"
BTN_PICK_GROUP = "Выбрать группу"
BTN_PICK_USER = "Выбрать пользователя"
BTN_LOG_CHANNEL = "Канал для журнала"
BTN_LOG_GROUP = "Группа для журнала"

# Подписи прошлых версий (у пользователей может остаться старая клавиатура)
# и текстовые алиасы: вместо кнопки можно написать слово или /команду.
_ALIASES: dict[str, str] = {
    "⚙️ мои группы": BTN_GROUPS, "📊 статус": BTN_STATUS, "➕ подключить группу": BTN_CONNECT,
    "ℹ️ помощь": BTN_HELP, "❌ отмена": BTN_CANCEL,
    "группы": BTN_GROUPS, "мои группы": BTN_GROUPS, "настройки": BTN_GROUPS, "панель": BTN_GROUPS,
    "меню": BTN_GROUPS, "статус": BTN_STATUS, "помощь": BTN_HELP, "справка": BTN_HELP,
    "отмена": BTN_CANCEL, "отменить": BTN_CANCEL, "стоп": BTN_CANCEL, "назад": BTN_CANCEL,
}


def menu_text(label: str):
    """Фильтр текста кнопки reply-клавиатуры: подпись, старая подпись или алиас."""
    def check(text: object) -> bool:
        if not isinstance(text, str):
            return False
        key = text.strip().lower()
        return text == label or _ALIASES.get(key) == label or key == label.lower()
    return check

# request_id для request_chat / request_users
REQ_CONNECT_GROUP = 1
REQ_RES_CHANNEL = 2
REQ_RES_GROUP = 3
REQ_TRUSTED = 4
REQ_LOG_CHANNEL = 5
REQ_LOG_GROUP = 6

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
# Бот в канале журнала: публиковать сообщения.
LOG_CHANNEL_RIGHTS = _rights(can_post_messages=True)
# Бот в обязательном ресурсе: администратор (нужно для проверки канала) + ссылки-приглашения.
RESOURCE_RIGHTS = _rights(can_invite_users=True)


def _key(text: str, icon: ce.Emoji, **kw) -> KeyboardButton:
    return KeyboardButton(text=text, icon_custom_emoji_id=icon.id, **kw)


def _btn(text: str, icon: ce.Emoji | None = None, **kw) -> Btn:
    return Btn(text=text, icon_custom_emoji_id=icon.id if icon else None, **kw)


def _reply(rows: list[list[KeyboardButton]], placeholder: str) -> ReplyKeyboardMarkup:
    # is_persistent=False: свайп «назад» прячет кнопки (а не закрывает чат),
    # открыть их снова — значком клавиатуры в поле ввода.
    return ReplyKeyboardMarkup(
        keyboard=rows, resize_keyboard=True, is_persistent=False, input_field_placeholder=placeholder
    )


def main_menu(owner: bool = False) -> ReplyKeyboardMarkup:
    """Главное меню в личке. Кнопки «Админ-меню» здесь больше нет:
    глобальная админка владельца открывается командой /admin."""
    rows = [
        [_key(BTN_GROUPS, ce.GEAR), _key(BTN_STATUS, ce.GAUGE)],
        [_key(
            BTN_CONNECT, ce.PLUS,
            request_chat=KeyboardButtonRequestChat(
                request_id=REQ_CONNECT_GROUP, chat_is_channel=False,
                user_administrator_rights=GROUP_RIGHTS, bot_administrator_rights=GROUP_RIGHTS,
                request_title=True,
            ),
        )],
        [_key(BTN_HELP, ce.INFO)],
    ]
    return _reply(rows, "Выберите действие")


def pick_resource() -> ReplyKeyboardMarkup:
    return _reply(
        [
            [
                _key(
                    BTN_PICK_CHANNEL, ce.MEGAPHONE,
                    request_chat=KeyboardButtonRequestChat(
                        request_id=REQ_RES_CHANNEL, chat_is_channel=True,
                        user_administrator_rights=RESOURCE_RIGHTS, bot_administrator_rights=RESOURCE_RIGHTS,
                        request_title=True, request_username=True,
                    ),
                ),
                _key(
                    BTN_PICK_GROUP, ce.PEOPLE,
                    request_chat=KeyboardButtonRequestChat(
                        request_id=REQ_RES_GROUP, chat_is_channel=False,
                        user_administrator_rights=RESOURCE_RIGHTS, bot_administrator_rights=RESOURCE_RIGHTS,
                        request_title=True, request_username=True,
                    ),
                ),
            ],
            [_key(BTN_CANCEL, ce.CROSS)],
        ],
        "Выберите канал или группу",
    )


def pick_trusted() -> ReplyKeyboardMarkup:
    return _reply(
        [
            [_key(
                BTN_PICK_USER, ce.PERSON_ADD,
                # user_is_bot не задан: можно выбрать и людей, и ботов (их реклама не удаляется).
                request_users=KeyboardButtonRequestUsers(request_id=REQ_TRUSTED, max_quantity=10),
            )],
            [_key(BTN_CANCEL, ce.CROSS)],
        ],
        "Выберите пользователей",
    )


def pick_log() -> ReplyKeyboardMarkup:
    return _reply(
        [
            [
                _key(
                    BTN_LOG_CHANNEL, ce.MEGAPHONE,
                    request_chat=KeyboardButtonRequestChat(
                        request_id=REQ_LOG_CHANNEL, chat_is_channel=True,
                        user_administrator_rights=LOG_CHANNEL_RIGHTS, bot_administrator_rights=LOG_CHANNEL_RIGHTS,
                        request_title=True,
                    ),
                ),
                _key(
                    BTN_LOG_GROUP, ce.PEOPLE,
                    request_chat=KeyboardButtonRequestChat(
                        request_id=REQ_LOG_GROUP, chat_is_channel=False, bot_is_member=True, request_title=True,
                    ),
                ),
            ],
            [_key(BTN_CANCEL, ce.CROSS)],
        ],
        "Куда писать журнал",
    )


# ---------- inline ----------
def _kb(rows: list[list[Btn]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=rows)


def add_to_group_url(bot_username: str) -> str:
    return f"https://t.me/{bot_username}?startgroup=setup&admin={STARTGROUP_RIGHTS}"


def resources(items: Iterable[Resource]) -> InlineKeyboardMarkup:
    return _kb([
        [_btn(r.title[:60], ce.MEGAPHONE if r.kind == "channel" else ce.PEOPLE, url=r.url, style="primary")]
        for r in items
    ])


def start_link(
    bot_username: str, payload: str, text: str = "Пройти проверку", icon: ce.Emoji = ce.SHIELD_CHECK
) -> InlineKeyboardMarkup:
    return _kb([[_btn(text, icon, url=f"https://t.me/{bot_username}?start={payload}", style="primary")]])


def open_settings(bot_username: str) -> InlineKeyboardMarkup:
    return start_link(bot_username, "setup", "Открыть настройки", ce.GEAR)


def group_connect(group_id: int) -> InlineKeyboardMarkup:
    return _kb([[_btn("Подключить защиту", ce.SHIELD_CHECK, callback_data=f"gs:{group_id}", style="success")]])


def captcha(captcha_id: str, options: Sequence[str]) -> InlineKeyboardMarkup:
    buttons = [Btn(text=o, callback_data=f"cap:{captcha_id}:{i}") for i, o in enumerate(options)]
    return _kb([buttons[:3], buttons[3:]])


def panel(group: Group) -> InlineKeyboardMarkup:
    """Главный экран группы: только разделы, без длинного списка настроек."""
    g = group.chat_id
    return _kb(
        [
            [_btn("Обзор", ce.GAUGE, callback_data=f"pa:{g}:home"),
             _btn("Модерация", ce.HAND, callback_data=f"pa:{g}:mod")],
            [_btn("Антиспам", ce.SHIELD, callback_data=f"pa:{g}:spam"),
             _btn("Участники", ce.PEOPLE, callback_data=f"pa:{g}:people")],
            [_btn("Статистика", ce.LIST, callback_data=f"pa:{g}:stats"),
             _btn("Настройки", ce.GEAR, callback_data=f"pa:{g}:settings")],
            [_btn("Мои группы", ce.BACK, callback_data="pg")],
        ]
    )


def panel_moderation(group: Group) -> InlineKeyboardMarkup:
    g = group.chat_id
    return _kb([
        [_btn("Предупреждения", ce.WARN, callback_data=f"pa:{g}:warns")],
        [_btn("Мут", ce.MUTE, callback_data=f"pa:{g}:mute")],
        [_back_home(g)],
    ])


def panel_spam(group: Group) -> InlineKeyboardMarkup:
    g = group.chat_id
    flood = (ce.BADGE, "success") if group.flood_enabled else (ce.STOP, "danger")
    ads = (ce.BADGE, "success") if group.ads_enabled else (ce.STOP, "danger")
    mat = (ce.BADGE, "success") if group.mat_enabled else (ce.STOP, "danger")
    nsfw = (ce.BADGE, "success") if group.nsfw_enabled else (ce.STOP, "danger")
    voice = (ce.BADGE, "success") if group.voice_text_enabled else (ce.STOP, "danger")
    return _kb([
        [_btn("Флуд", flood[0], callback_data=f"pa:{g}:flood", style=flood[1]),
         _btn("Реклама", ads[0], callback_data=f"pa:{g}:tads", style=ads[1])],
        [_btn("Антимат", mat[0], callback_data=f"pa:{g}:tmat", style=mat[1]),
         _btn("Анти-18+", nsfw[0], callback_data=f"pa:{g}:tnsfw", style=nsfw[1])],
        [_btn("Голосовые → текст", voice[0], callback_data=f"pa:{g}:tvoice", style=voice[1])],
        [_back_home(g)],
    ])


def panel_people(group: Group) -> InlineKeyboardMarkup:
    g = group.chat_id
    return _kb([
        [_btn("Ранги", ce.PEOPLE, callback_data=f"pa:{g}:ranks"),
         _btn("Доверенные", ce.PERSON, callback_data=f"pa:{g}:trust")],
        [_back_home(g)],
    ])


def panel_settings(group: Group) -> InlineKeyboardMarkup:
    g = group.chat_id
    sub = (ce.BADGE, "success") if group.sub_enabled else (ce.STOP, "danger")
    journal = (ce.LIST, "success") if group.log_chat_id else (ce.LIST, None)
    return _kb([
        [_btn("Подписка", sub[0], callback_data=f"pa:{g}:tsub", style=sub[1])],
        [_btn("Каналы и группы", ce.MEGAPHONE, callback_data=f"pa:{g}:list")],
        [_btn("Журнал", journal[0], callback_data=f"pa:{g}:log", style=journal[1])],
        [_btn("Удалить группу", ce.TRASH, callback_data=f"pa:{g}:drop", style="danger")],
        [_back_home(g)],
    ])


def resources_menu(group_id: int, count: int) -> InlineKeyboardMarkup:
    g = group_id
    row = [_btn("Добавить", ce.PLUS, callback_data=f"pa:{g}:add", style="primary")]
    if count:
        row.append(_btn("Удалить", ce.MINUS, callback_data=f"pa:{g}:del"))
    return _kb([row, [_back_to(g, "settings")]])


def flood_menu(group: Group) -> InlineKeyboardMarkup:
    g = group.chat_id
    on = group.flood_enabled
    return _kb(
        [
            [_btn("Выключить" if on else "Включить", ce.STOP if on else ce.BADGE,
                  callback_data=f"pa:{g}:tflood", style="danger" if on else "success")],
            [_btn(name, icon, callback_data=f"pv:{g}:c:{n}:10",
                  style="primary" if group.captcha_threshold == n and group.flood_window == 10 else None)
             for name, icon, n in (("Мягко", ce.SHIELD, 12), ("Обычно", ce.SHIELD_CHECK, 8),
                                   ("Строго", ce.SHIELD_ALERT, 5))],
            [_back_to(g, "spam")],
        ]
    )


def captcha_presets(group_id: int) -> InlineKeyboardMarkup:
    g = group_id
    return _kb(
        [
            [_btn("Мягко · 12 за 10 с", ce.SHIELD, callback_data=f"pv:{g}:c:12:10", style="success")],
            [_btn("Обычно · 8 за 10 с", ce.SHIELD_CHECK, callback_data=f"pv:{g}:c:8:10", style="primary")],
            [_btn("Строго · 5 за 10 с", ce.SHIELD_ALERT, callback_data=f"pv:{g}:c:5:10", style="danger")],
            [_back_to(g, "spam")],
        ]
    )


def mute_presets(group: Group) -> InlineKeyboardMarkup:
    g = group.chat_id
    n = max(group.mute_threshold, group.captcha_threshold + 1)
    rows = [
        [_btn("10 мин", ce.TIMER, callback_data=f"pv:{g}:m:{n}:10"),
         _btn("30 мин", ce.TIMER, callback_data=f"pv:{g}:m:{n}:30")],
        [_btn("1 час", ce.CLOCK, callback_data=f"pv:{g}:m:{n}:60"),
         _btn("1 день", ce.CLOCK, callback_data=f"pv:{g}:m:{n}:1440")],
        [_back_to(g, "mod")],
    ]
    return _kb(rows)


# Пресеты варнов: (лимит, минуты мута; 0 — бан)
WARN_PRESETS = ((3, 1440), (3, 10080), (5, 1440), (3, 0))


def warn_presets(group: Group) -> InlineKeyboardMarkup:
    g = group.chat_id
    rows = []
    for limit, minutes in WARN_PRESETS:
        label = f"{limit} → " + ("бан" if minutes == 0 else "мут " + format_duration(minutes * 60))
        current = (group.warn_limit, group.warn_mute_minutes) == (limit, minutes)
        rows.append([_btn(label, ce.BADGE if current else (ce.STOP if minutes == 0 else ce.WARN),
                          callback_data=f"pv:{g}:w:{limit}:{minutes}",
                          style="success" if current else ("danger" if minutes == 0 else None))])
    rows.append([_back_to(g, "mod")])
    return _kb(rows)


def journal(group: Group) -> InlineKeyboardMarkup:
    g = group.chat_id
    rows = []
    if group.log_chat_id:
        rows.append([_btn("Выключить журнал", ce.STOP, callback_data=f"pa:{g}:logoff", style="danger")])
    rows.append([_back_to(g, "settings")])
    return _kb(rows)


def report_actions(group_id: int, user_id: int, message_id: int) -> InlineKeyboardMarkup:
    base = f"rp:{group_id}:{user_id}:{message_id}"
    return _kb([
        [_btn("Удалить", ce.TRASH, callback_data=f"{base}:d", style="primary"),
         _btn("Мут 1 час", ce.MUTE, callback_data=f"{base}:m")],
        [_btn("Бан", ce.STOP, callback_data=f"{base}:b", style="danger"),
         _btn("Отклонить", ce.CROSS, callback_data=f"{base}:x")],
    ])


def open_group(url: str) -> InlineKeyboardMarkup:
    return _kb([[_btn("Открыть группу", ce.PEOPLE, url=url, style="primary")]])


def join_link(url: str) -> InlineKeyboardMarkup:
    return _kb([[_btn("Вернуться в группу", ce.PERSON_ADD, url=url, style="primary")]])


def amnesty_confirm(user_id: int) -> InlineKeyboardMarkup:
    return _kb([[
        _btn("Разбанить всех", ce.BADGE, callback_data=f"am:{user_id}:y", style="danger"),
        _btn("Отмена", ce.CROSS, callback_data=f"am:{user_id}:n"),
    ]])


def delete_resources(group_id: int, items: Sequence[Resource]) -> InlineKeyboardMarkup:
    rows = [[_btn(r.title[:60], ce.TRASH, callback_data=f"pd:{group_id}:{r.id}", style="danger")] for r in items]
    rows.append([_back_to(group_id, "settings")])
    return _kb(rows)


def _back(group_id: int) -> Btn:
    return _btn("Назад", ce.BACK, callback_data=f"pn:{group_id}")


def _back_home(group_id: int) -> Btn:
    return _btn("Назад", ce.BACK, callback_data=f"pa:{group_id}:home")


def _back_to(group_id: int, target: str) -> Btn:
    return _btn("Назад", ce.BACK, callback_data=f"pa:{group_id}:{target}")


def panel_back(group_id: int, target: str, label: str = "Назад") -> InlineKeyboardMarkup:
    return _kb([[_btn(label, ce.BACK, callback_data=f"pa:{group_id}:{target}")]])


def me_menu(is_owner: bool = False) -> InlineKeyboardMarkup:
    """Личный кабинет: профиль, Luna, группы, помощь; владельцу — его инструменты."""
    rows = [
        [_btn("Профиль", ce.PERSON, callback_data="me:profile"),
         _btn("Luna", ce.BADGE, callback_data="luna:home")],
        [_btn("Мои группы", ce.SHIELD, callback_data="pg"),
         _btn("Помощь", ce.INFO, callback_data="me:help")],
    ]
    if is_owner:
        rows.append([_btn("Самообслуживание", ce.PERSON, callback_data="me"),
                     _btn("Владелец бота", ce.LOCK, callback_data="ad:menu")])
    return _kb(rows)


def luna_menu() -> InlineKeyboardMarkup:
    return _kb([
        [_btn("Купить Luna", ce.PLUS, callback_data="luna:buy", style="primary"),
         _btn("История", ce.LIST, callback_data="luna:history")],
        [_btn("Назад", ce.BACK, callback_data="me:home")],
    ])


def luna_packs(packs) -> InlineKeyboardMarkup:
    rows = [
        [_btn(f"{amount} Luna · {stars} ⭐", ce.BADGE, callback_data=f"luna:pay:{amount}")]
        for amount, stars in packs
    ]
    rows.append([_btn("Назад", ce.BACK, callback_data="luna:home")])
    return _kb(rows)


def luna_back() -> InlineKeyboardMarkup:
    return _kb([[_btn("Назад", ce.BACK, callback_data="luna:home")]])


def open_group_panel(bot_username: str, group_id: int) -> InlineKeyboardMarkup:
    url = f"https://t.me/{bot_username}?start=a_{group_id}"
    return _kb([[_btn("Открыть панель", ce.GEAR, url=url, style="primary")]])


def me_back() -> InlineKeyboardMarkup:
    return _kb([[_btn("Назад", ce.BACK, callback_data="me:home")]])


def drop_confirm(group_id: int) -> InlineKeyboardMarkup:
    return _kb([[
        _btn("Удалить", ce.TRASH, callback_data=f"pa:{group_id}:dropy", style="danger"),
        _btn("Отмена", ce.CROSS, callback_data=f"pn:{group_id}"),
    ]])


def not_ad(group_id: int, bot_id: int) -> InlineKeyboardMarkup:
    return _kb([[_btn("Это не реклама", ce.BADGE, callback_data=f"na:{group_id}:{bot_id}")]])


def to_groups() -> InlineKeyboardMarkup:
    return _kb([[_btn("Мои группы", ce.BACK, callback_data="pg")]])


def back(group_id: int) -> InlineKeyboardMarkup:
    return _kb([[_back(group_id)]])


def groups(items: Sequence[Group]) -> InlineKeyboardMarkup:
    return _kb([[_btn(g.title[:60] or str(g.chat_id), ce.SHIELD, callback_data=f"pn:{g.chat_id}")] for g in items])


def help_links(guide_url: str | None, bot_username: str) -> InlineKeyboardMarkup | None:
    rows = []
    if guide_url:
        rows.append([_btn("Полная справка", ce.LIST, url=guide_url, style="primary")])
    rows.append([_btn("Поиск в любом чате", ce.INFO, switch_inline_query_current_chat="")])
    return _kb(rows)


# =====================================================================
# Панель владельца (/a) и мультиботы
# =====================================================================
def owner_home_kb() -> InlineKeyboardMarkup:
    return _kb([
        [_btn("Группы", ce.PEOPLE, callback_data="ow:g"),
         _btn("Наказания", ce.WARN, callback_data="ow:punish")],
        [_btn("Антимат", ce.STOP, callback_data="ow:sec:mat"),
         _btn("Анти-18+", ce.LOCK, callback_data="ow:sec:nsfw")],
        [_btn("Антиспам", ce.SHIELD, callback_data="ow:sec:flood"),
         _btn("Антиреклама", ce.TRASH, callback_data="ow:sec:ads")],
        [_btn("Доверенные", ce.PERSON, callback_data="ow:trusted"),
         _btn("Журнал", ce.LIST, callback_data="ow:journal")],
        [_btn("Мультиботы", ce.SHIELD, callback_data="mb:home"),
         _btn("Экономика", ce.BADGE, callback_data="ow:eco")],
        [_btn("Статистика", ce.GAUGE, callback_data="ow:set"),
         _btn("Мои группы", ce.BACK, callback_data="pg")],
    ])


def owner_groups_kb(groups) -> InlineKeyboardMarkup:
    rows = [[_btn(g.title[:50] or str(g.chat_id), ce.SHIELD, callback_data=f"ow:o:{g.chat_id}")]
            for g in groups]
    rows.append([_btn("Назад", ce.BACK, callback_data="ow:home")])
    return _kb(rows)


def owner_group_kb(group: Group) -> InlineKeyboardMarkup:
    g = group.chat_id
    mat = (ce.BADGE, "success") if group.mat_enabled else (ce.STOP, "danger")
    nsfw = (ce.BADGE, "success") if group.nsfw_enabled else (ce.STOP, "danger")
    ads = (ce.BADGE, "success") if group.ads_enabled else (ce.STOP, "danger")
    flood = (ce.BADGE, "success") if group.flood_enabled else (ce.STOP, "danger")
    log_ = (ce.BADGE, "success") if group.log_chat_id else (ce.LIST, None)
    return _kb([
        [_btn("Антимат", mat[0], callback_data=f"ow:t:{g}:mat", style=mat[1]),
         _btn("Анти-18+", nsfw[0], callback_data=f"ow:t:{g}:nsfw", style=nsfw[1])],
        [_btn("Антиреклама", ads[0], callback_data=f"ow:t:{g}:ads", style=ads[1]),
         _btn("Антиспам", flood[0], callback_data=f"ow:t:{g}:flood", style=flood[1])],
        [_btn("Система наказаний", ce.WARN, callback_data=f"ow:p:{g}")],
        [_btn("Доверенные", ce.PERSON, callback_data=f"ow:tr:{g}"),
         _btn("Журнал", log_[0], callback_data=f"ow:jl:{g}", style=log_[1])],
        [_btn("Настройки группы", ce.GEAR, callback_data=f"pn:{g}"),
         _btn("Назад", ce.BACK, callback_data="ow:g")],
    ])


def owner_section_kb(field: str, groups) -> InlineKeyboardMarkup:
    rows = []
    for group in groups:
        on = {
            "mat": group.mat_enabled, "nsfw": group.nsfw_enabled,
            "ads": group.ads_enabled, "flood": group.flood_enabled,
        }.get(field, False)
        rows.append([_btn(
            f"{group.title[:38] or group.chat_id} · {'вкл' if on else 'выкл'}",
            ce.BADGE if on else ce.STOP,
            callback_data=f"ow:t:{group.chat_id}:{field}",
            style="success" if on else "danger",
        )])
    rows.append([_btn("Назад", ce.BACK, callback_data="ow:home")])
    return _kb(rows)


def owner_punish_kb(groups) -> InlineKeyboardMarkup:
    rows = [[_btn(g.title[:50] or str(g.chat_id), ce.WARN, callback_data=f"ow:p:{g.chat_id}")]
            for g in groups]
    rows.append([_btn("Назад", ce.BACK, callback_data="ow:home")])
    return _kb(rows)


def punish_kinds_kb(group_id: int, kinds) -> InlineKeyboardMarkup:
    rows = [[_btn(label, ce.WARN, callback_data=f"ow:k:{group_id}:{kind}")]
            for kind, label, _ in kinds]
    rows.append([_btn("Назад", ce.BACK, callback_data=f"ow:o:{group_id}")])
    return _kb(rows)


def punish_kind_kb(group_id: int, kind: str, levels: int = 4) -> InlineKeyboardMarkup:
    rows = [[_btn(f"Нарушение №{n}", ce.WARN, callback_data=f"ow:e:{group_id}:{kind}:{n}")
             for n in range(1, levels + 1)]]
    rows.append([
        _btn("Сброс: нет", ce.TIMER, callback_data=f"ow:rs:{group_id}:{kind}:0"),
        _btn("7 дней", ce.TIMER, callback_data=f"ow:rs:{group_id}:{kind}:604800"),
    ])
    rows.append([
        _btn("30 дней", ce.TIMER, callback_data=f"ow:rs:{group_id}:{kind}:2592000"),
        _btn("90 дней", ce.TIMER, callback_data=f"ow:rs:{group_id}:{kind}:7776000"),
    ])
    rows.append([_btn("Назад", ce.BACK, callback_data=f"ow:p:{group_id}")])
    return _kb(rows)


# Короткие коды действий для callback (лимит 64 байта).
LEVEL_ACTION_CODES = {
    "delete_only": "d", "warn": "w", "mute": "m", "ban": "b",
    "delete_warn": "dw", "delete_mute": "dm", "delete_ban": "db",
}
LEVEL_CODE_ACTIONS = {v: k for k, v in LEVEL_ACTION_CODES.items()}


def punish_level_kb(group_id: int, kind: str, number: int, current: str,
                    warn_limit: int = 1) -> InlineKeyboardMarkup:
    def act(action: str, label: str, icon: ce.Emoji, style: str | None = None) -> Btn:
        return _btn(label, icon, style="primary" if action == current else style,
                    callback_data=f"ow:la:{group_id}:{kind}:{number}:{LEVEL_ACTION_CODES[action]}")

    rows = [
        [act("delete_only", "Удалить", ce.TRASH),
         act("warn", "Пред", ce.WARN)],
        [act("mute", "Мут", ce.MUTE),
         act("ban", "Бан", ce.STOP, "danger")],
        [act("delete_warn", "Удалить+пред", ce.WARN),
         act("delete_mute", "Удалить+мут", ce.MUTE)],
        [act("delete_ban", "Удалить+бан", ce.STOP, "danger")],
    ]
    if current in ("warn", "delete_warn"):
        rows.append([
            _btn(f"Предов: {value}", ce.WARN,
                 style="primary" if value == warn_limit else None,
                 callback_data=f"ow:lw:{group_id}:{kind}:{number}:{value}")
            for value in (1, 2, 3, 5)
        ])
    if current in ("mute", "delete_mute"):
        rows.append([
            _btn("10 мин", ce.TIMER, callback_data=f"ow:lm:{group_id}:{kind}:{number}:600"),
            _btn("1 час", ce.TIMER, callback_data=f"ow:lm:{group_id}:{kind}:{number}:3600"),
            _btn("24 ч", ce.TIMER, callback_data=f"ow:lm:{group_id}:{kind}:{number}:86400"),
        ])
    if current in ("ban", "delete_ban"):
        rows.append([
            _btn("1 день", ce.TIMER, callback_data=f"ow:lb:{group_id}:{kind}:{number}:86400"),
            _btn("7 дней", ce.TIMER, callback_data=f"ow:lb:{group_id}:{kind}:{number}:604800"),
            _btn("Навсегда", ce.STOP, callback_data=f"ow:lb:{group_id}:{kind}:{number}:0", style="danger"),
        ])
    rows.append([_btn("Назад", ce.BACK, callback_data=f"ow:k:{group_id}:{kind}")])
    return _kb(rows)


def owner_saved_kb(group_id: int, kind: str, number: int) -> InlineKeyboardMarkup:
    return _kb([
        [_btn("К уровню", ce.WARN, callback_data=f"ow:e:{group_id}:{kind}:{number}"),
         _btn("К нарушению", ce.LIST, callback_data=f"ow:k:{group_id}:{kind}")],
    ])


def bots_home_kb(price: int, has_bots: bool) -> InlineKeyboardMarkup:
    rows = [[_btn(f"Создать бота · {price} Luna", ce.PLUS, callback_data="mb:new", style="primary")]]
    rows.append([_btn("Назад", ce.BACK, callback_data="me:home")])
    return _kb(rows)


def bots_list_kb(bots) -> InlineKeyboardMarkup:
    rows = [[_btn(f"@{b.bot_username}"[:60], ce.BADGE if b.is_active else ce.STOP,
                  callback_data=f"mb:b:{b.id}")] for b in bots]
    rows.append([_btn("Создать бота", ce.PLUS, callback_data="mb:new", style="primary")])
    rows.append([_btn("Назад", ce.BACK, callback_data="ow:home")])
    return _kb(rows)


def bot_confirm_kb() -> InlineKeyboardMarkup:
    return _kb([
        [_btn("Подтвердить и списать", ce.BADGE, callback_data="mb:create", style="success")],
        [_btn("Отмена", ce.CROSS, callback_data="mb:cancel")],
    ])


def bot_panel_kb(bot_id: int, active: bool) -> InlineKeyboardMarkup:
    return _kb([
        [_btn("Выключить" if active else "Включить", ce.STOP if active else ce.BADGE,
              callback_data=f"mb:t:{bot_id}", style="danger" if active else "success"),
         _btn("Группы", ce.PEOPLE, callback_data=f"mb:g:{bot_id}")],
        [_btn("Удалить бота", ce.TRASH, callback_data=f"mb:da:{bot_id}", style="danger")],
        [_btn("Назад", ce.BACK, callback_data="mb:home")],
    ])


def bot_groups_kb(bot, groups) -> InlineKeyboardMarkup:
    rows = [[_btn(g.group_title[:45] or str(g.group_id), ce.TRASH,
                  callback_data=f"mb:gr:{bot.id}:{g.group_id}", style="danger")]
            for g in groups]
    rows.append([_btn("Добавить в группу", ce.PLUS, url=add_to_group_url(bot.bot_username), style="success")])
    rows.append([_btn("Назад", ce.BACK, callback_data=f"mb:b:{bot.id}")])
    return _kb(rows)


def bot_delete_kb(bot_id: int) -> InlineKeyboardMarkup:
    return _kb([[
        _btn("Удалить", ce.TRASH, callback_data=f"mb:d:{bot_id}", style="danger"),
        _btn("Отмена", ce.CROSS, callback_data=f"mb:b:{bot_id}"),
    ]])


def owner_economy_kb() -> InlineKeyboardMarkup:
    return _kb([
        [_btn("Купить Luna", ce.PLUS, callback_data="luna:buy"),
         _btn("История Luna", ce.LIST, callback_data="luna:history")],
        [_btn("Назад", ce.BACK, callback_data="ow:home")],
    ])


def owner_settings_kb(main: bool = True) -> InlineKeyboardMarkup:
    rows = [[_btn("Обновить", ce.GAUGE, callback_data="ow:set")]]
    if main:
        rows.append([_btn("Общая статистика", ce.GAUGE, callback_data="ad:menu"),
                     _btn("Копия базы", ce.LIST, callback_data="ad:backup")])
    rows.append([_btn("Мультиботы", ce.SHIELD, callback_data="mb:home"),
                 _btn("Назад", ce.BACK, callback_data="ow:home")])
    return _kb(rows)


def owner_pick_group_kb(prefix: str, groups) -> InlineKeyboardMarkup:
    rows = [[_btn(g.title[:50] or str(g.chat_id), ce.SHIELD,
                  callback_data=f"{prefix}:{g.chat_id}")] for g in groups]
    rows.append([_btn("Назад", ce.BACK, callback_data="ow:home")])
    return _kb(rows)


def bot_cancel_kb() -> InlineKeyboardMarkup:
    return _kb([[_btn("Отмена", ce.CROSS, callback_data="mb:cancel")]])


def bot_created_kb(bot_id: int | None) -> InlineKeyboardMarkup:
    rows = []
    if bot_id is not None:
        rows.append([_btn("Открыть бота", ce.SHIELD, callback_data=f"mb:b:{bot_id}",
                          style="success")])
    rows.append([_btn("Мои боты", ce.LIST, callback_data="mb:home")])
    return _kb(rows)
