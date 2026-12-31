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

from collections.abc import Iterable, Sequence

from aiogram.types import (
    ChatAdministratorRights,
    InlineKeyboardMarkup,
    KeyboardButton,
    KeyboardButtonRequestChat,
    KeyboardButtonRequestUsers,
    ReplyKeyboardMarkup,
)
from aiogram.types import InlineKeyboardButton as Btn

from . import emoji as ce
from . import navigation as nav
from .models import Group, Resource
from .services.adconfig import THRESHOLDS
from .services.moderation import format_duration

# ---------- подписи кнопок главного меню ----------
# Иконки — премиум-эмодзи через icon_custom_emoji_id, в тексте кнопки эмодзи нет.
BTN_GROUPS = nav.MAIN_GROUPS
BTN_STATUS = "Статус"
BTN_CONNECT = "Подключить группу"
BTN_HELP = nav.MAIN_HELP
BTN_ADMIN = "Админ-меню"
BTN_PROFILE = nav.MAIN_PROFILE
BTN_MULTIBOT = nav.MAIN_MULTIBOT
BTN_BUY = nav.MAIN_BUY
BTN_CANCEL = "Отмена"
BTN_PICK_CHANNEL = "Выбрать канал"
BTN_PICK_GROUP = "Выбрать группу"
BTN_PICK_USER = "Выбрать пользователя"
BTN_LOG_CHANNEL = "Канал для журнала"
BTN_LOG_GROUP = "Группа для журнала"

# Подписи прошлых версий (у пользователей может остаться старая клавиатура)
# и текстовые алиасы: вместо кнопки можно написать слово или /команду.
_ALIASES: dict[str, str] = {
    "⚙️ мои группы": BTN_GROUPS,
    "мои группы": BTN_GROUPS,
    "управление группами": BTN_GROUPS,
    "группы": BTN_GROUPS,
    "настройки": BTN_GROUPS,
    "панель": BTN_GROUPS,
    "меню": BTN_GROUPS,
    "📊 статус": BTN_STATUS,
    "статус": BTN_STATUS,
    "➕ подключить группу": BTN_CONNECT,
    "профиль": BTN_PROFILE,
    "мой профиль": BTN_PROFILE,
    "я": BTN_PROFILE,
    "мультибот": BTN_MULTIBOT,
    "мои боты": BTN_MULTIBOT,
    "купить luna": BTN_BUY,
    "купить луну": BTN_BUY,
    "помощь": BTN_HELP,
    "справка": BTN_HELP,
    "ℹ️ помощь": BTN_HELP,
    "отмена": BTN_CANCEL,
    "отменить": BTN_CANCEL,
    "стоп": BTN_CANCEL,
    "назад": BTN_CANCEL,
    "❌ отмена": BTN_CANCEL,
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
    base = {
        "is_anonymous": False,
        "can_manage_chat": False,
        "can_delete_messages": False,
        "can_manage_video_chats": False,
        "can_restrict_members": False,
        "can_promote_members": False,
        "can_change_info": False,
        "can_invite_users": False,
        "can_post_stories": False,
        "can_edit_stories": False,
        "can_delete_stories": False,
        "can_send_welcome_messages": False,
    }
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


def connect_group() -> ReplyKeyboardMarkup:
    """Пустое состояние «Мои группы»: выбор группы окном Telegram."""
    return _reply(
        [
            [
                _key(
                    BTN_CONNECT,
                    ce.PLUS,
                    request_chat=KeyboardButtonRequestChat(
                        request_id=REQ_CONNECT_GROUP,
                        chat_is_channel=False,
                        bot_administrator_rights=GROUP_RIGHTS,
                        request_title=True,
                    ),
                )
            ],
            [_key(BTN_CANCEL, ce.CROSS)],
        ],
        "Выберите группу для подключения",
    )


def main_menu() -> ReplyKeyboardMarkup:
    """Пять пользовательских разделов в едином порядке. Dev-инструменты сюда не входят."""
    rows = [
        [_key(BTN_GROUPS, ce.SHIELD), _key(BTN_MULTIBOT, ce.GEAR)],
        [_key(BTN_PROFILE, ce.PERSON), _key(BTN_BUY, ce.BADGE)],
        [_key(BTN_HELP, ce.INFO)],
    ]
    return _reply(rows, "Откройте нужный раздел")


def pick_resource() -> ReplyKeyboardMarkup:
    return _reply(
        [
            [
                _key(
                    BTN_PICK_CHANNEL,
                    ce.MEGAPHONE,
                    request_chat=KeyboardButtonRequestChat(
                        request_id=REQ_RES_CHANNEL,
                        chat_is_channel=True,
                        user_administrator_rights=RESOURCE_RIGHTS,
                        bot_administrator_rights=RESOURCE_RIGHTS,
                        request_title=True,
                        request_username=True,
                    ),
                ),
                _key(
                    BTN_PICK_GROUP,
                    ce.PEOPLE,
                    request_chat=KeyboardButtonRequestChat(
                        request_id=REQ_RES_GROUP,
                        chat_is_channel=False,
                        user_administrator_rights=RESOURCE_RIGHTS,
                        bot_administrator_rights=RESOURCE_RIGHTS,
                        request_title=True,
                        request_username=True,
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
            [
                _key(
                    BTN_PICK_USER,
                    ce.PERSON_ADD,
                    # user_is_bot не задан: можно выбрать и людей, и ботов (их реклама не удаляется).
                    request_users=KeyboardButtonRequestUsers(request_id=REQ_TRUSTED, max_quantity=10),
                )
            ],
            [_key(BTN_CANCEL, ce.CROSS)],
        ],
        "Выберите пользователей",
    )


def pick_log() -> ReplyKeyboardMarkup:
    return _reply(
        [
            [
                _key(
                    BTN_LOG_CHANNEL,
                    ce.MEGAPHONE,
                    request_chat=KeyboardButtonRequestChat(
                        request_id=REQ_LOG_CHANNEL,
                        chat_is_channel=True,
                        user_administrator_rights=LOG_CHANNEL_RIGHTS,
                        bot_administrator_rights=LOG_CHANNEL_RIGHTS,
                        request_title=True,
                    ),
                ),
                _key(
                    BTN_LOG_GROUP,
                    ce.PEOPLE,
                    request_chat=KeyboardButtonRequestChat(
                        request_id=REQ_LOG_GROUP,
                        chat_is_channel=False,
                        bot_is_member=True,
                        request_title=True,
                    ),
                ),
            ],
            [_key(BTN_CANCEL, ce.CROSS)],
        ],
        "Куда писать журнал",
    )


# ---------- inline ----------
def _kb(rows: list[list[Btn]]) -> InlineKeyboardMarkup:
    if any(b.callback_data is not None and not 1 <= len(b.callback_data.encode()) <= 64 for row in rows for b in row):
        raise ValueError("Некорректная длина callback_data")
    return InlineKeyboardMarkup(inline_keyboard=[row for row in rows if row])


def add_to_group_url(bot_username: str) -> str:
    return f"https://t.me/{bot_username}?startgroup=setup&admin={STARTGROUP_RIGHTS}"


def resources(items: Iterable[Resource], check: bool = False) -> InlineKeyboardMarkup:
    rows = [
        [_btn(r.title[:60], ce.MEGAPHONE if r.kind == "channel" else ce.PEOPLE, url=r.url, style="primary")]
        for r in items
    ]
    if check:
        rows.append([_btn("Проверить подписку", callback_data="sub:check")])
    return _kb(rows)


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


def panel(group: Group, page: int = 0) -> InlineKeyboardMarkup:
    """Главный экран группы: шесть разделов в едином порядке."""
    g = group.chat_id
    return _kb(
        [
            [
                _btn("Обзор", ce.GAUGE, callback_data=f"pa:{g}:stats"),
                _btn("Модерация", ce.HAND, callback_data=f"pa:{g}:mod"),
            ],
            [
                _btn("Защита сообщества", ce.SHIELD, callback_data=f"pa:{g}:spam"),
                _btn("Участники и персонал", ce.PEOPLE, callback_data=f"pa:{g}:people"),
            ],
            [
                _btn("Автоматизация", ce.MEGAPHONE, callback_data=f"pa:{g}:al"),
                _btn("Настройки", ce.GEAR, callback_data=f"pa:{g}:settings"),
            ],
            [
                _btn("Мои группы", ce.BACK, callback_data=f"pg:{page}" if page else "pg"),
                _btn("Меню", ce.BACK, callback_data="home:show"),
            ],
        ]
    )


def panel_moderation(group: Group) -> InlineKeyboardMarkup:
    g = group.chat_id
    return _kb(
        [
            [_btn("Правила наказаний", ce.WARN, callback_data=f"pa:{g}:penalties")],
            [_btn("Предупреждения", ce.WARN, callback_data=f"pa:{g}:warns")],
            [_btn("Мут", ce.MUTE, callback_data=f"pa:{g}:mute")],
            [_back_home(g), _btn("Меню", ce.BACK, callback_data="home:show")],
        ]
    )


def panel_spam(group: Group) -> InlineKeyboardMarkup:
    g = group.chat_id
    flood = (ce.BADGE, "success") if group.flood_enabled else (ce.STOP, "danger")
    ads = (ce.BADGE, "success") if group.ads_enabled else (ce.STOP, "danger")
    mat = (ce.BADGE, "success") if group.mat_enabled else (ce.STOP, "danger")
    nsfw = (ce.BADGE, "success") if group.nsfw_enabled else (ce.STOP, "danger")
    voice = (ce.BADGE, "success") if group.voice_text_enabled else (ce.STOP, "danger")
    return _kb(
        [
            [
                _btn("Флуд", flood[0], callback_data=f"pa:{g}:flood", style=flood[1]),
                _btn("Реклама", ads[0], callback_data=f"pa:{g}:tads:{int(not group.ads_enabled)}", style=ads[1]),
            ],
            [
                _btn(
                    "Порог рекламы: " + str(THRESHOLDS[group.ads_level]),
                    ce.GEAR,
                    callback_data=f"pa:{g}:adlevel:{(group.ads_level + 1) % len(THRESHOLDS)}",
                ),
                _btn(
                    "Наблюдение" if group.ads_observe else "Удаление",
                    ce.SHIELD,
                    callback_data=f"pa:{g}:adwatch:{int(not group.ads_observe)}",
                ),
            ],
            [_btn(f"Белый список ботов ({len(group.ads_allow.split())})", ce.BADGE, callback_data=f"pa:{g}:adallow")],
            [
                _btn("Антимат", mat[0], callback_data=f"pa:{g}:tmat:{int(not group.mat_enabled)}", style=mat[1]),
                _btn("Анти-18+", nsfw[0], callback_data=f"pa:{g}:tnsfw:{int(not group.nsfw_enabled)}", style=nsfw[1]),
            ],
            [
                _btn(
                    "Голосовые → текст",
                    voice[0],
                    callback_data=f"pa:{g}:tvoice:{int(not group.voice_text_enabled)}",
                    style=voice[1],
                )
            ],
            [_back_home(g), _btn("Меню", ce.BACK, callback_data="home:show")],
        ]
    )


def panel_people(group: Group) -> InlineKeyboardMarkup:
    g = group.chat_id
    return _kb(
        [
            [
                _btn("Ранги", ce.PEOPLE, callback_data=f"pa:{g}:ranks"),
                _btn("Доверенные", ce.PERSON, callback_data=f"pa:{g}:trust"),
            ],
            [_back_home(g), _btn("Меню", ce.BACK, callback_data="home:show")],
        ]
    )


def panel_settings(group: Group) -> InlineKeyboardMarkup:
    g = group.chat_id
    sub = (ce.BADGE, "success") if group.sub_enabled else (ce.STOP, "danger")
    journal = (ce.LIST, "success") if group.log_chat_id else (ce.LIST, None)
    return _kb(
        [
            [_btn("Подписка", sub[0], callback_data=f"pa:{g}:tsub:{int(not group.sub_enabled)}", style=sub[1])],
            [_btn("Каналы и группы", ce.MEGAPHONE, callback_data=f"pa:{g}:list")],
            [_btn("Журнал", journal[0], callback_data=f"pa:{g}:log", style=journal[1])],
            [
                _btn("Права команд", ce.LOCK, callback_data=f"pa:{g}:perm"),
                _btn("Префиксы команд", ce.GEAR, callback_data=f"pa:{g}:prefix"),
            ],
            [_btn("Удалить группу", ce.TRASH, callback_data=f"pa:{g}:drop", style="danger")],
            [_back_home(g), _btn("Меню", ce.BACK, callback_data="home:show")],
        ]
    )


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
            [
                _btn(
                    "Выключить" if on else "Включить",
                    ce.STOP if on else ce.BADGE,
                    callback_data=f"pa:{g}:tflood:{int(not group.flood_enabled)}",
                    style="danger" if on else "success",
                )
            ],
            [
                _btn(
                    name,
                    icon,
                    callback_data=f"pv:{g}:c:{n}:10",
                    style="primary" if group.captcha_threshold == n and group.flood_window == 10 else None,
                )
                for name, icon, n in (
                    ("Мягко", ce.SHIELD, 12),
                    ("Обычно", ce.SHIELD_CHECK, 8),
                    ("Строго", ce.SHIELD_ALERT, 5),
                )
            ],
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
        [
            _btn("10 мин", ce.TIMER, callback_data=f"pv:{g}:m:{n}:10"),
            _btn("30 мин", ce.TIMER, callback_data=f"pv:{g}:m:{n}:30"),
        ],
        [
            _btn("1 час", ce.CLOCK, callback_data=f"pv:{g}:m:{n}:60"),
            _btn("1 день", ce.CLOCK, callback_data=f"pv:{g}:m:{n}:1440"),
        ],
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
        rows.append(
            [
                _btn(
                    label,
                    ce.BADGE if current else (ce.STOP if minutes == 0 else ce.WARN),
                    callback_data=f"pv:{g}:w:{limit}:{minutes}",
                    style="success" if current else ("danger" if minutes == 0 else None),
                )
            ]
        )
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
    return _kb(
        [
            [
                _btn("Удалить", ce.TRASH, callback_data=f"{base}:d", style="primary"),
                _btn("Мут 1 час", ce.MUTE, callback_data=f"{base}:m"),
            ],
            [
                _btn("Бан", ce.STOP, callback_data=f"{base}:b", style="danger"),
                _btn("Отклонить", ce.CROSS, callback_data=f"{base}:x"),
            ],
        ]
    )


def open_group(url: str) -> InlineKeyboardMarkup:
    return _kb([[_btn("Открыть группу", ce.PEOPLE, url=url, style="primary")]])


def join_link(url: str) -> InlineKeyboardMarkup:
    return _kb([[_btn("Вернуться в группу", ce.PERSON_ADD, url=url, style="primary")]])


def amnesty_confirm(user_id: int, nonce: str) -> InlineKeyboardMarkup:
    return _kb(
        [
            [
                _btn("Разбанить всех", ce.BADGE, callback_data=f"am:{user_id}:y:{nonce}", style="danger"),
                _btn("Отмена", ce.CROSS, callback_data=f"am:{user_id}:n:{nonce}"),
            ]
        ]
    )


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


# ---------- панель: система призывов ----------
def mention_menu(group: Group) -> InlineKeyboardMarkup:
    g = group.chat_id
    on = (ce.BADGE, "success") if group.mention_enabled else (ce.STOP, "danger")
    media = (ce.BADGE, "success") if group.mention_media_enabled else (ce.STOP, "danger")
    cat = "все известные" if group.mention_category == "all" else f"активные {group.mention_window_days} дн."
    return _kb(
        [
            [
                _btn(
                    "Призывы: вкл" if group.mention_enabled else "Призывы: выкл",
                    on[0],
                    callback_data=f"pa:{g}:al_toggle",
                    style=on[1],
                )
            ],
            [
                _btn(f"Категория: {cat}", ce.PEOPLE, callback_data=f"pa:{g}:al_cat"),
                _btn(
                    "Медиа: вкл" if group.mention_media_enabled else "Медиа: выкл",
                    media[0],
                    callback_data=f"pa:{g}:al_media",
                    style=media[1],
                ),
            ],
            [
                _btn("Шаблоны", ce.LIST, callback_data=f"pa:{g}:al_tpls"),
                _btn("Исключения", ce.STOP, callback_data=f"pa:{g}:al_excs"),
            ],
            [
                _btn("Задержки", ce.TIMER, callback_data=f"pa:{g}:al_delays"),
                _btn("Доступ", ce.LOCK, callback_data=f"pa:{g}:al_allow"),
            ],
            [_btn("История призывов", ce.CLOCK, callback_data=f"pa:{g}:al_hist")],
            [_btn("Назад", ce.BACK, callback_data=f"pa:{g}:home")],
        ]
    )


def mention_templates_kb(group_id: int, templates) -> InlineKeyboardMarkup:
    g = group_id
    rows = [
        [_btn(f"Удалить: {t.name}"[:50], ce.TRASH, callback_data=f"pa:{g}:al_tpldel:{t.id}", style="danger")]
        for t in templates
    ]
    rows.append([_btn("Добавить шаблон", ce.PLUS, callback_data=f"pa:{g}:al_tpladd", style="primary")])
    rows.append([_btn("Назад", ce.BACK, callback_data=f"pa:{g}:al_tpls_back")])
    return _kb(rows)


def mention_exclusions_kb(group: Group, exclusions) -> InlineKeyboardMarkup:
    g = group.chat_id
    admins = (ce.BADGE, "success") if group.mention_exclude_admins else (ce.STOP, "danger")
    bots = (ce.BADGE, "success") if group.mention_exclude_bots else (ce.STOP, "danger")
    black = (ce.BADGE, "success") if group.mention_exclude_blacklist else (ce.STOP, "danger")
    opt = (ce.BADGE, "success") if group.mention_respect_optout else (ce.STOP, "danger")
    rows = [
        [
            _btn(
                "Администраторы " + ("искл." if group.mention_exclude_admins else "зовём"),
                admins[0],
                callback_data=f"pa:{g}:al_admins",
                style=admins[1],
            ),
            _btn(
                "Боты " + ("искл." if group.mention_exclude_bots else "зовём"),
                bots[0],
                callback_data=f"pa:{g}:al_bots",
                style=bots[1],
            ),
        ],
        [
            _btn(
                "Чёрный список " + ("искл." if group.mention_exclude_blacklist else "нет"),
                black[0],
                callback_data=f"pa:{g}:al_black",
                style=black[1],
            ),
            _btn(
                "Отказы " + ("учитыв." if group.mention_respect_optout else "нет"),
                opt[0],
                callback_data=f"pa:{g}:al_opt",
                style=opt[1],
            ),
        ],
    ]
    for e in exclusions[:20]:
        name = (e.name or str(e.user_id))[:28]
        rows.append([_btn(f"Убрать: {name}", ce.MINUS, callback_data=f"pa:{g}:al_excdel:{e.user_id}")])
    rows.append([_btn("Добавить в чёрный список", ce.PLUS, callback_data=f"pa:{g}:al_excadd", style="primary")])
    rows.append([_btn("Назад", ce.BACK, callback_data=f"pa:{g}:al")])
    return _kb(rows)


def mention_allowed_kb(group_id: int, ids: Sequence[int]) -> InlineKeyboardMarkup:
    g = group_id
    rows = [[_btn(f"Убрать доступ: {uid}", ce.MINUS, callback_data=f"pa:{g}:al_allowdel:{uid}")] for uid in ids[:20]]
    rows.append([_btn("Разрешить администратору", ce.PLUS, callback_data=f"pa:{g}:al_allowadd", style="primary")])
    rows.append([_btn("Назад", ce.BACK, callback_data=f"pa:{g}:al")])
    return _kb(rows)


def mention_delays_kb(group: Group) -> InlineKeyboardMarkup:
    g = group.chat_id
    rows = []
    cool = [
        _btn(
            ("без паузы" if sec == 0 else f"{sec // 60} мин"),
            ce.TIMER,
            callback_data=f"pa:{g}:al_cd:{sec}",
            style="primary" if group.mention_cooldown == sec else None,
        )
        for sec in (0, 60, 300, 900)
    ]
    rows.append(cool)
    rows.append(
        [
            _btn(
                "Пауза 30 мин",
                ce.TIMER,
                callback_data=f"pa:{g}:al_cd:1800",
                style="primary" if group.mention_cooldown == 1800 else None,
            )
        ]
    )
    interval = [
        _btn(
            f"интервал {sec} с",
            ce.CLOCK,
            callback_data=f"pa:{g}:al_int:{sec}",
            style="primary" if group.mention_interval == sec else None,
        )
        for sec in (0, 1, 2, 3)
    ]
    rows.append(interval)
    rows.append([_btn("Назад", ce.BACK, callback_data=f"pa:{g}:al_delays_back")])
    return _kb(rows)


def me_menu(is_owner: bool = False) -> InlineKeyboardMarkup:
    """Профиль — только данные пользователя. Без дублей разделов и dev-кнопок.

    Разработчику доступна отдельная кнопка самообслуживания (только в основном
    боте и только при точном DEV_ID; проверка повторяется в обработчике)."""
    rows = [
        [_btn("Обновить", ce.GAUGE, callback_data="me:profile")],
        [_btn("Мои группы", callback_data="pg"), _btn("Мои боты", callback_data="mb:home")],
        [_btn("Купить Luna", callback_data="luna:buy"), _btn("История", callback_data="luna:history")],
    ]
    if is_owner:
        rows[0].append(_btn("Самообслуживание", ce.PERSON, callback_data="me"))
    rows.append([_btn("Главное меню", ce.BACK, callback_data="home:show")])
    return _kb(rows)


def luna_menu() -> InlineKeyboardMarkup:
    return _kb(
        [
            [
                _btn("Купить Luna", ce.PLUS, callback_data="luna:buy", style="primary"),
                _btn("История", ce.LIST, callback_data="luna:history"),
            ],
            [_btn("Главное меню", ce.BACK, callback_data="home:show")],
        ]
    )


def luna_packs(packs) -> InlineKeyboardMarkup:
    rows = [
        [_btn(f"{amount} Luna · {stars} Stars", ce.BADGE, callback_data=f"luna:pay:{amount}")]
        for amount, stars in packs
    ]
    rows.append([_btn("Назад", ce.BACK, callback_data="luna:home")])
    return _kb(rows)


def luna_back() -> InlineKeyboardMarkup:
    return _kb(
        [
            [_btn("Назад", ce.BACK, callback_data="luna:home")],
            [_btn("Главное меню", ce.BACK, callback_data="home:show")],
        ]
    )


def open_group_panel(bot_username: str, group_id: int) -> InlineKeyboardMarkup:
    url = f"https://t.me/{bot_username}?start=a_{group_id}"
    return _kb([[_btn("Открыть панель", ce.GEAR, url=url, style="primary")]])


def me_back() -> InlineKeyboardMarkup:
    return _kb([[_btn("Назад", ce.BACK, callback_data="me:home")]])


def drop_confirm(group_id: int, nonce: str) -> InlineKeyboardMarkup:
    return _kb(
        [
            [
                _btn("Удалить группу", ce.TRASH, callback_data=f"pa:{group_id}:dropy:{nonce}", style="danger"),
                _btn("Отмена", ce.CROSS, callback_data=f"pn:{group_id}"),
            ]
        ]
    )


def not_ad(group_id: int, bot_id: int) -> InlineKeyboardMarkup:
    return _kb([[_btn("Это не реклама", ce.BADGE, callback_data=f"na:{group_id}:{bot_id}")]])


def to_groups() -> InlineKeyboardMarkup:
    return _kb([[_btn("Мои группы", ce.BACK, callback_data="pg")]])


def back(group_id: int) -> InlineKeyboardMarkup:
    return _kb([[_back(group_id)]])


def groups(items: Sequence[Group], page: int = 0, username: str = "") -> InlineKeyboardMarkup:
    pages = max(1, (len(items) + 7) // 8)
    page = min(max(page, 0), pages - 1)
    rows = [
        [_btn(g.title[:48] or str(g.chat_id), ce.SHIELD, callback_data=f"pn:{g.chat_id}")]
        for g in items[page * 8 : page * 8 + 8]
    ]
    if pages > 1:
        rows.append([_btn(f"‹ {page}", callback_data=f"pg:{page - 1}")] if page else [])
        if page + 1 < pages:
            rows[-1].append(_btn(f"{page + 2} ›", callback_data=f"pg:{page + 1}"))
    if username:
        rows.append([_btn("Добавить группу", ce.PLUS, url=add_to_group_url(username))])
    rows.append([_btn("Меню", ce.BACK, callback_data="home:show")])
    return _kb(rows)


def prefixes(group: Group) -> InlineKeyboardMarkup:
    gid = group.chat_id
    rows = []
    for key, label, on in (
        ("bang", "!", "!" in group.command_prefixes),
        ("dot", ".", "." in group.command_prefixes),
        ("bare", "Без префикса", group.bare_commands),
    ):
        rows.append([_btn(("🟢 " if on else "⚪ ") + label, callback_data=f"pa:{gid}:prefix:{key}:{int(not on)}")])
    return _kb([*rows, [_back_to(gid, "settings"), _btn("Меню", ce.BACK, callback_data="home:show")]])


def help_links(guide_url: str | None, bot_username: str) -> InlineKeyboardMarkup | None:
    """Кнопки под справкой: полная статья, интерактивные разделы, поиск."""
    rows = []
    rows.append(
        [
            _btn("Быстрый старт", ce.INFO, callback_data="hs:start"),
            _btn("Все команды", ce.LIST, callback_data="catalog:0"),
        ]
    )
    rows.extend(
        [
            [
                _btn("Модерация", ce.HAND, callback_data="category:moderation"),
                _btn("Защита", ce.SHIELD, callback_data="category:protection"),
            ],
            [
                _btn("Участники", ce.PEOPLE, callback_data="category:members"),
                _btn("Автоматизация", ce.MEGAPHONE, callback_data="category:automation"),
            ],
            [
                _btn("Вопросы", ce.INFO, callback_data="hs:faq"),
                _btn("Профиль и Luna", ce.PERSON, callback_data="category:account"),
            ],
        ]
    )
    if guide_url:
        rows.append([_btn("Полная справка", ce.LIST, url=guide_url, style="primary")])
    rows.append(
        [
            _btn("Разделы справки", ce.INFO, callback_data="help:menu"),
            _btn("Поиск в любом чате", ce.LIST, switch_inline_query_current_chat=""),
        ]
    )
    rows.append([_btn("Меню", ce.BACK, callback_data="home:show")])
    return _kb(rows)


def help_sections_kb(sections, back: str = "help:home") -> InlineKeyboardMarkup:
    """Интерактивный список разделов справки (по два в строке)."""
    rows = []
    current = []
    for section in sections:
        current.append(_btn(section.title[:32], ce.INFO, callback_data=f"hs:{section.key}"))
        if len(current) == 2:
            rows.append(current)
            current = []
    if current:
        rows.append(current)
    rows.append([_btn("Назад", ce.BACK, callback_data=back)])
    return _kb(rows)


def help_section_kb(prev_key: str | None = None, next_key: str | None = None) -> InlineKeyboardMarkup:
    """Навигация внутри раздела справки: соседние разделы и возврат."""
    nav = []
    if prev_key:
        nav.append(_btn("Назад", ce.BACK, callback_data=f"hs:{prev_key}"))
    if next_key:
        nav.append(_btn("Далее", ce.BACK, callback_data=f"hs:{next_key}"))
    rows = [nav] if nav else []
    rows.append(
        [
            _btn("Все разделы", ce.LIST, callback_data="help:menu"),
            _btn("К справке", ce.INFO, callback_data="help:home"),
        ]
    )
    return _kb(rows)


def help_results_kb(page: int, pages: int) -> InlineKeyboardMarkup:
    """Пагинация результатов поиска по справке."""
    nav = []
    if page > 0:
        nav.append(_btn("Назад", ce.BACK, callback_data=f"help:page:{page - 1}"))
    if page + 1 < pages:
        nav.append(_btn("Далее", ce.BACK, callback_data=f"help:page:{page + 1}"))
    rows = [nav] if nav else []
    rows.append(
        [
            _btn("Разделы справки", ce.INFO, callback_data="help:menu"),
            _btn("Новый поиск", ce.LIST, switch_inline_query_current_chat=""),
        ]
    )
    rows.append([_btn("К справке", ce.BACK, callback_data="help:home")])
    return _kb(rows)


# =====================================================================
# Панель владельца (/a) и мультиботы
# =====================================================================
def owner_home_kb() -> InlineKeyboardMarkup:
    """Хаб разработчика: 6 кнопок, без дублей пользовательских разделов."""
    return _kb(
        [
            [
                _btn("Группы", ce.PEOPLE, callback_data="ow:g"),
                _btn("Пользователи", ce.PERSON, callback_data="ow:users"),
            ],
            [
                _btn("Наказания", ce.WARN, callback_data="ow:punish"),
                _btn("Экономика", ce.BADGE, callback_data="ow:eco"),
            ],
            [_btn("Статистика", ce.GAUGE, callback_data="ow:set")],
            [_btn("Главное меню", ce.BACK, callback_data="home:show")],
        ]
    )


def owner_groups_kb(groups, page: int = 0, page_size: int = 8) -> InlineKeyboardMarkup:
    start = max(0, page) * page_size
    page_items = groups[start : start + page_size]
    rows = [[_btn(g.title[:45] or str(g.chat_id), ce.SHIELD, callback_data=f"ow:o:{g.chat_id}")] for g in page_items]
    nav = []
    if page > 0:
        nav.append(_btn("← Назад", ce.BACK, callback_data=f"ow:g:{page - 1}"))
    if start + page_size < len(groups):
        nav.append(_btn("Далее →", ce.BACK, callback_data=f"ow:g:{page + 1}"))
    if nav:
        rows.append(nav)
    rows.append([_btn("Назад", ce.BACK, callback_data="ow:home")])
    return _kb(rows)


def owner_group_kb(group: Group) -> InlineKeyboardMarkup:
    g = group.chat_id
    mat = (ce.BADGE, "success") if group.mat_enabled else (ce.STOP, "danger")
    nsfw = (ce.BADGE, "success") if group.nsfw_enabled else (ce.STOP, "danger")
    ads = (ce.BADGE, "success") if group.ads_enabled else (ce.STOP, "danger")
    flood = (ce.BADGE, "success") if group.flood_enabled else (ce.STOP, "danger")
    log_ = (ce.BADGE, "success") if group.log_chat_id else (ce.LIST, None)
    return _kb(
        [
            [
                _btn("Антимат", mat[0], callback_data=f"ow:t:{g}:mat", style=mat[1]),
                _btn("Анти-18+", nsfw[0], callback_data=f"ow:t:{g}:nsfw", style=nsfw[1]),
            ],
            [
                _btn("Антиреклама", ads[0], callback_data=f"ow:t:{g}:ads", style=ads[1]),
                _btn("Антифлуд", flood[0], callback_data=f"ow:t:{g}:flood", style=flood[1]),
            ],
            [
                _btn("Система наказаний", ce.WARN, callback_data=f"ow:p:{g}"),
                _btn("Журнал", log_[0], callback_data=f"ow:jl:{g}", style=log_[1]),
            ],
            [_btn("Назад", ce.BACK, callback_data="ow:g")],
        ]
    )


def owner_section_kb(field: str, groups) -> InlineKeyboardMarkup:
    rows = []
    for group in groups:
        on = {
            "mat": group.mat_enabled,
            "nsfw": group.nsfw_enabled,
            "ads": group.ads_enabled,
            "flood": group.flood_enabled,
        }.get(field, False)
        rows.append(
            [
                _btn(
                    f"{group.title[:38] or group.chat_id} · {'вкл' if on else 'выкл'}",
                    ce.BADGE if on else ce.STOP,
                    callback_data=f"ow:t:{group.chat_id}:{field}",
                    style="success" if on else "danger",
                )
            ]
        )
    rows.append([_btn("Назад", ce.BACK, callback_data="ow:home")])
    return _kb(rows)


def owner_punish_kb(groups) -> InlineKeyboardMarkup:
    rows = [[_btn(g.title[:50] or str(g.chat_id), ce.WARN, callback_data=f"ow:p:{g.chat_id}")] for g in groups]
    rows.append([_btn("Назад", ce.BACK, callback_data="ow:home")])
    return _kb(rows)


def punish_kinds_kb(group_id: int, kinds) -> InlineKeyboardMarkup:
    rows = [[_btn(label, ce.WARN, callback_data=f"ow:k:{group_id}:{kind}")] for kind, label, _ in kinds]
    rows.append([_btn("Назад", ce.BACK, callback_data=f"ow:o:{group_id}")])
    return _kb(rows)


def punish_kind_kb(group_id: int, kind: str, levels: int = 4) -> InlineKeyboardMarkup:
    rows = [
        [_btn(f"Нарушение №{n}", ce.WARN, callback_data=f"ow:e:{group_id}:{kind}:{n}") for n in range(1, levels + 1)]
    ]
    rows.append(
        [
            _btn("Сброс: нет", ce.TIMER, callback_data=f"ow:rs:{group_id}:{kind}:0"),
            _btn("7 дней", ce.TIMER, callback_data=f"ow:rs:{group_id}:{kind}:604800"),
        ]
    )
    rows.append(
        [
            _btn("30 дней", ce.TIMER, callback_data=f"ow:rs:{group_id}:{kind}:2592000"),
            _btn("90 дней", ce.TIMER, callback_data=f"ow:rs:{group_id}:{kind}:7776000"),
        ]
    )
    rows.append([_btn("Назад", ce.BACK, callback_data=f"ow:p:{group_id}")])
    return _kb(rows)


# Короткие коды действий для callback (лимит 64 байта).
LEVEL_ACTION_CODES = {
    "delete_only": "d",
    "warn": "w",
    "mute": "m",
    "ban": "b",
    "delete_warn": "dw",
    "delete_mute": "dm",
    "delete_ban": "db",
}
LEVEL_CODE_ACTIONS = {v: k for k, v in LEVEL_ACTION_CODES.items()}


def punish_level_kb(group_id: int, kind: str, number: int, current: str, warn_limit: int = 1) -> InlineKeyboardMarkup:
    def act(action: str, label: str, icon: ce.Emoji, style: str | None = None) -> Btn:
        return _btn(
            label,
            icon,
            style="primary" if action == current else style,
            callback_data=f"ow:la:{group_id}:{kind}:{number}:{LEVEL_ACTION_CODES[action]}",
        )

    rows = [
        [act("delete_only", "Удалить", ce.TRASH), act("warn", "Пред", ce.WARN)],
        [act("mute", "Мут", ce.MUTE), act("ban", "Бан", ce.STOP, "danger")],
        [act("delete_warn", "Удалить+пред", ce.WARN), act("delete_mute", "Удалить+мут", ce.MUTE)],
        [act("delete_ban", "Удалить+бан", ce.STOP, "danger")],
    ]
    if current in ("warn", "delete_warn"):
        rows.append(
            [
                _btn(
                    f"Предов: {value}",
                    ce.WARN,
                    style="primary" if value == warn_limit else None,
                    callback_data=f"ow:lw:{group_id}:{kind}:{number}:{value}",
                )
                for value in (1, 2, 3, 5)
            ]
        )
    if current in ("mute", "delete_mute"):
        rows.append(
            [
                _btn("10 мин", ce.TIMER, callback_data=f"ow:lm:{group_id}:{kind}:{number}:600"),
                _btn("1 час", ce.TIMER, callback_data=f"ow:lm:{group_id}:{kind}:{number}:3600"),
                _btn("24 ч", ce.TIMER, callback_data=f"ow:lm:{group_id}:{kind}:{number}:86400"),
            ]
        )
    if current in ("ban", "delete_ban"):
        rows.append(
            [
                _btn("1 день", ce.TIMER, callback_data=f"ow:lb:{group_id}:{kind}:{number}:86400"),
                _btn("7 дней", ce.TIMER, callback_data=f"ow:lb:{group_id}:{kind}:{number}:604800"),
                _btn("Навсегда", ce.STOP, callback_data=f"ow:lb:{group_id}:{kind}:{number}:0", style="danger"),
            ]
        )
    rows.append([_btn("Назад", ce.BACK, callback_data=f"ow:k:{group_id}:{kind}")])
    return _kb(rows)


def bots_list_kb(bots, page: int = 0, pages: int = 1, query: str | None = None) -> InlineKeyboardMarkup:
    rows = []
    for b in bots:
        running = b.is_active and getattr(b, "runtime_status", "stopped") in ("running", "starting")
        rows.append(
            [
                _btn(
                    f"@{b.bot_username}"[:52] + (" · ошибка" if getattr(b, "last_error", None) and b.is_active else ""),
                    ce.BADGE if running else ce.STOP,
                    callback_data=f"mb:b:{b.id}",
                )
            ]
        )
    if pages > 1:
        nav = []
        if page > 0:
            nav.append(_btn("← Назад", ce.BACK, callback_data=f"mb:list:{page - 1}"))
        if page + 1 < pages:
            nav.append(_btn("Далее →", ce.BACK, callback_data=f"mb:list:{page + 1}"))
        if nav:
            rows.append(nav)
    rows.append(
        [
            _btn("Создать бота", ce.PLUS, callback_data="mb:new", style="primary"),
            _btn("Добавить бота", ce.PLUS, callback_data="mb:add", style="primary"),
        ]
    )
    if query:
        rows.append(
            [
                _btn("Найти", ce.LIST, callback_data="mb:search"),
                _btn("Сбросить поиск", ce.CROSS, callback_data="mb:home"),
            ]
        )
    else:
        rows.append([_btn("Найти", ce.LIST, callback_data="mb:search")])
    rows.append([_btn("Главное меню", ce.BACK, callback_data="home:show")])
    return _kb(rows)


def bot_new_kb() -> InlineKeyboardMarkup:
    return _kb(
        [
            [_btn("Открыть @BotFather", ce.PLUS, url="https://t.me/BotFather", style="primary")],
            [_btn("Добавить созданного бота", ce.SHIELD_CHECK, callback_data="mb:add", style="success")],
            [_btn("Назад", ce.BACK, callback_data="mb:home")],
        ]
    )


def bot_cancel_kb(target: str = "mb:home", label: str = "Отмена") -> InlineKeyboardMarkup:
    return _kb([[_btn(label, ce.CROSS, callback_data=target)]])


def bot_confirm_kb(nonce: str, price: int) -> InlineKeyboardMarkup:
    return _kb(
        [
            [_btn(f"Подключить за {price} Luna", ce.BADGE, callback_data=f"mb:create:{nonce}", style="success")],
            [_btn("Отмена", ce.CROSS, callback_data="mb:cancel")],
        ]
    )


def bot_retoken_confirm_kb(bot_id: int, nonce: str) -> InlineKeyboardMarkup:
    return _kb(
        [
            [_btn("Подтвердить замену", ce.BADGE, callback_data=f"mb:rtc:{bot_id}:{nonce}", style="success")],
            [_btn("Отмена", ce.CROSS, callback_data=f"mb:set:{bot_id}")],
        ]
    )


def bot_panel_kb(bot) -> InlineKeyboardMarkup:
    """Панель бота: 7 основных кнопок. Управление токеном — в «Настройках»."""
    bot_id = bot.id if hasattr(bot, "id") else int(bot)
    return _kb(
        [
            [
                _btn("Группы", ce.PEOPLE, callback_data=f"mb:g:{bot_id}"),
                _btn("Настройки", ce.GEAR, callback_data=f"mb:set:{bot_id}"),
            ],
            [
                _btn("Команды", ce.LIST, callback_data=f"mb:cmds:{bot_id}"),
                _btn("Профиль", ce.PERSON, callback_data=f"mb:prof:{bot_id}"),
            ],
            [
                _btn("Статистика", ce.GAUGE, callback_data=f"mb:stat:{bot_id}"),
                _btn("Журнал ошибок", ce.WARN, callback_data=f"mb:err:{bot_id}"),
            ],
            [_btn("Назад", ce.BACK, callback_data="mb:home")],
        ]
    )


def bot_settings_kb(bot) -> InlineKeyboardMarkup:
    bot_id = bot.id if hasattr(bot, "id") else int(bot)
    active = bool(getattr(bot, "is_active", True))
    return _kb(
        [
            [
                _btn(
                    "Остановить" if active else "Запустить",
                    ce.STOP if active else ce.BADGE,
                    callback_data=f"mb:t:{bot_id}:{int(not active)}",
                    style="danger" if active else "success",
                ),
                _btn("Сменить токен", ce.LOCK, callback_data=f"mb:rt:{bot_id}"),
            ],
            [
                _btn("Удалить бота", ce.TRASH, callback_data=f"mb:da:{bot_id}", style="danger"),
                _btn("Назад", ce.BACK, callback_data=f"mb:b:{bot_id}"),
            ],
        ]
    )


def bot_commands_kb(bot_id: int) -> InlineKeyboardMarkup:
    return _kb(
        [
            [
                _btn("Установить команды", ce.CHECKLIST, callback_data=f"mb:cmdapply:{bot_id}", style="success"),
                _btn("Сбросить", ce.CROSS, callback_data=f"mb:cmdreset:{bot_id}"),
            ],
            [_btn("Назад", ce.BACK, callback_data=f"mb:b:{bot_id}")],
        ]
    )


def bot_profile_kb(bot_id: int) -> InlineKeyboardMarkup:
    return _kb(
        [
            [_btn("Применить профиль", ce.BADGE, callback_data=f"mb:profapply:{bot_id}", style="success")],
            [
                _btn("Обновить", ce.GAUGE, callback_data=f"mb:prof:{bot_id}"),
                _btn("Назад", ce.BACK, callback_data=f"mb:b:{bot_id}"),
            ],
        ]
    )


def bot_stats_kb(bot_id: int) -> InlineKeyboardMarkup:
    return _kb(
        [
            [
                _btn("Обновить", ce.GAUGE, callback_data=f"mb:stat:{bot_id}"),
                _btn("Назад", ce.BACK, callback_data=f"mb:b:{bot_id}"),
            ],
        ]
    )


def bot_errors_kb(bot_id: int) -> InlineKeyboardMarkup:
    return _kb(
        [
            [
                _btn("Обновить", ce.GAUGE, callback_data=f"mb:err:{bot_id}"),
                _btn("Назад", ce.BACK, callback_data=f"mb:b:{bot_id}"),
            ],
        ]
    )


def bot_groups_kb(bot, groups) -> InlineKeyboardMarkup:
    rows = [
        [
            _btn(
                g.group_title[:45] or str(g.group_id),
                ce.TRASH,
                callback_data=f"mb:gr:{bot.id}:{g.group_id}",
                style="danger",
            )
        ]
        for g in groups
    ]
    rows.append([_btn("Добавить в группу", ce.PLUS, url=add_to_group_url(bot.bot_username), style="success")])
    rows.append([_btn("Назад", ce.BACK, callback_data=f"mb:b:{bot.id}")])
    return _kb(rows)


def bot_delete_kb(bot_id: int, nonce: str) -> InlineKeyboardMarkup:
    return _kb(
        [
            [
                _btn("Удалить бота", ce.TRASH, callback_data=f"mb:d:{bot_id}:{nonce}", style="danger"),
                _btn("Отмена", ce.CROSS, callback_data=f"mb:b:{bot_id}"),
            ]
        ]
    )


def owner_economy_kb() -> InlineKeyboardMarkup:
    return _kb(
        [
            [
                _btn("Купить Luna", ce.PLUS, callback_data="luna:buy"),
                _btn("История Luna", ce.LIST, callback_data="luna:history"),
            ],
            [_btn("Назад", ce.BACK, callback_data="ow:home")],
        ]
    )


def owner_settings_kb(main: bool = True) -> InlineKeyboardMarkup:
    """Статистика без дублей: /admin и бэкап живут в своём меню ad:*."""
    return _kb(
        [
            [_btn("Обновить", ce.GAUGE, callback_data="ow:set")],
            [_btn("Назад", ce.BACK, callback_data="ow:home")],
        ]
    )


def owner_pick_group_kb(prefix: str, groups) -> InlineKeyboardMarkup:
    rows = [[_btn(g.title[:50] or str(g.chat_id), ce.SHIELD, callback_data=f"{prefix}:{g.chat_id}")] for g in groups]
    rows.append([_btn("Назад", ce.BACK, callback_data="ow:home")])
    return _kb(rows)


def bot_created_kb(bot_id: int | None) -> InlineKeyboardMarkup:
    rows = []
    if bot_id is not None:
        rows.append([_btn("Открыть бота", ce.SHIELD, callback_data=f"mb:b:{bot_id}", style="success")])
    rows.append([_btn("Мои боты", ce.LIST, callback_data="mb:home")])
    return _kb(rows)
