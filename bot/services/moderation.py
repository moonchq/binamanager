"""Команды модерации в группе: разбор текста команды.

Формат:  <команда> [кто] [срок] [причина]
  команда  — /mute, !мут, .мут или просто «мут» (см. ALIASES);
  кто      — ответ на сообщение, @username, ID или упоминание;
  срок     — 30м, 2ч, 1д, 1н, «1 час», «навсегда» (по умолчанию: мут — из
             настроек группы, бан — навсегда);
  причина  — остальной текст.

Команда без префикса («мут») срабатывает, только если понятно, к кому она
относится: в ответ на сообщение или с @username/ID — иначе это обычная речь."""

from __future__ import annotations

import re
from dataclasses import dataclass

# действие -> алиасы (первый — основное имя, оно же /команда)
ALIASES: dict[str, tuple[str, ...]] = {
    "mute": ("mute", "мут", "замутить", "заглушить", "ро", "ro"),
    "unmute": ("unmute", "размут", "размутить", "анмут", "разглушить"),
    "ban": ("ban", "бан", "забанить", "блок"),
    "unban": ("unban", "разбан", "разбанить", "анбан", "разблок"),
    "kick": ("kick", "кик", "кикнуть", "выгнать", "исключить"),
    "del": ("del", "удалить", "дел", "delete"),
    "trust": ("trust", "доверие", "доверять", "+доверие"),
    "untrust": ("untrust", "недоверие", "-доверие", "убрать доверие"),
}
_LOOKUP = {alias: action for action, names in ALIASES.items() for alias in names if " " not in alias}

# Какое право администратора нужно для действия.
NEEDS_RIGHT = {
    "mute": "restrict", "unmute": "restrict", "ban": "restrict", "unban": "restrict", "kick": "restrict",
    "del": "delete", "trust": None, "untrust": None,
}
# Действия, которые нельзя применять к администраторам.
PUNISHING = {"mute", "ban", "kick"}

FOREVER = 0
MIN_SECONDS = 60
MAX_SECONDS = 366 * 86400  # дольше Telegram считает «навсегда»

_UNITS = {
    "s": 1, "с": 1, "сек": 1, "секунд": 1, "секунды": 1, "секунду": 1,
    "m": 60, "min": 60, "м": 60, "мин": 60, "минут": 60, "минуты": 60, "минуту": 60,
    "h": 3600, "ч": 3600, "час": 3600, "часа": 3600, "часов": 3600,
    "d": 86400, "д": 86400, "дн": 86400, "день": 86400, "дня": 86400, "дней": 86400,
    "w": 604800, "н": 604800, "нед": 604800, "неделя": 604800, "недели": 604800, "недель": 604800, "неделю": 604800,
}
_FOREVER_WORDS = {"навсегда", "forever", "perm", "вечно", "0"}
_DURATION = re.compile(r"^(\d{1,6})([a-zа-я]*)$")
_USER_ID = re.compile(r"^\d{5,}$")
_USERNAME = re.compile(r"^@[A-Za-z][A-Za-z0-9_]{3,31}$")


@dataclass
class ModCommand:
    action: str
    explicit: bool  # с префиксом / ! .
    username: str | None = None
    user_id: int | None = None
    duration: int | None = None  # секунды, 0 — навсегда, None — по умолчанию
    reason: str = ""


def parse_duration(tokens: list[str]) -> tuple[int | None, int]:
    """(секунды или None, сколько токенов занято)."""
    if not tokens:
        return None, 0
    first = tokens[0].lower()
    if first in _FOREVER_WORDS:
        return FOREVER, 1
    m = _DURATION.match(first)
    if not m:
        return None, 0
    value, unit = int(m.group(1)), m.group(2)
    used = 1
    if not unit and len(tokens) > 1 and tokens[1].lower() in _UNITS:
        unit, used = tokens[1].lower(), 2
    if not unit:
        unit = "м"  # просто число — минуты
    if unit not in _UNITS:
        return None, 0
    return value * _UNITS[unit], used


def clamp_duration(seconds: int) -> int:
    if seconds == FOREVER or seconds > MAX_SECONDS:
        return FOREVER
    return max(seconds, MIN_SECONDS)


def format_duration(seconds: int) -> str:
    if seconds == FOREVER:
        return "навсегда"
    for size, names in ((604800, ("неделю", "недели", "недель")), (86400, ("день", "дня", "дней")),
                        (3600, ("час", "часа", "часов")), (60, ("минуту", "минуты", "минут"))):
        if seconds % size == 0 or (size == 60 and seconds >= 60):
            n = seconds // size
            return f"на {n} {_plural(n, names)}"
    return f"на {seconds} с"


def _plural(n: int, forms: tuple[str, str, str]) -> str:
    if n % 10 == 1 and n % 100 != 11:
        return forms[0]
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return forms[1]
    return forms[2]


def parse(text: str | None, bot_username: str) -> ModCommand | None:
    if not text:
        return None
    tokens = text.split()
    if not tokens:
        return None
    head = tokens[0]
    explicit = head[0] in "/!."
    if explicit:
        head = head[1:]
    if "@" in head:  # /mute@botname
        head, _, mentioned = head.partition("@")
        if mentioned.lower() != bot_username.lower():
            return None
    action = _LOOKUP.get(head.lower())
    rest = tokens[1:]
    if action is None and len(tokens) > 1:
        # «убрать доверие» — алиас из двух слов
        two = f"{tokens[0].lower()} {tokens[1].lower()}"
        if two in ("убрать доверие",):
            action, rest = "untrust", tokens[2:]
    if action is None:
        return None
    cmd = ModCommand(action=action, explicit=explicit)
    if rest and _USERNAME.match(rest[0]):
        cmd.username, rest = rest[0][1:], rest[1:]
    elif rest and _USER_ID.match(rest[0]):
        cmd.user_id, rest = int(rest[0]), rest[1:]
    if action in ("mute", "ban"):
        seconds, used = parse_duration(rest)
        if used:
            cmd.duration, rest = seconds, rest[used:]
    cmd.reason = " ".join(rest)[:200]
    return cmd
