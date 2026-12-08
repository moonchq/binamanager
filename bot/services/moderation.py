"""Команды модерации в группе: разбор текста команды.

Формат:  <команда> [кто] [на] [срок] [причина]
  команда  — /mute, !мут, .мут или просто «мут» (см. ALIASES);
  кто      — ответ на сообщение, @username, ID или упоминание;
  срок     — число без единицы — часы: «мут 30» = 30 часов;
             минуты: 30м, 30 м, 30мин, 30 мин, 30минут, 30 минут;
             часы: 2ч, 2 часа; дни: 1д, 1 день, 3дня; недели: 1н, 2 недели;
             «навсегда». Без срока: мут — 1 час, бан — навсегда;
             у предупреждения срок только с единицей («пред на 7 дней»), без срока — 30 дней;
  причина  — остальной текст, можно с новой строки:
             мут 1ч
             спам

«мут?» (любая команда со знаком вопроса) — подсказка, как пользоваться.

Команда без префикса («мут») срабатывает, только если понятно, к кому она
относится: в ответ на сообщение или с @username/ID — иначе это обычная речь."""

from __future__ import annotations

import re
from dataclasses import dataclass

# действие -> алиасы (первый — основное имя, оно же /команда)
ALIASES: dict[str, tuple[str, ...]] = {
    "mute": ("mute", "мут", "мьют", "замутить", "замьютить", "заглушить", "ро", "ro"),
    "unmute": ("unmute", "размут", "размутить", "анмут", "разглушить"),
    "ban": ("ban", "бан", "забанить", "блок"),
    "unban": ("unban", "разбан", "разбанить", "анбан", "разблок"),
    "kick": ("kick", "кик", "кикнуть", "выгнать", "исключить"),
    "del": ("del", "удалить", "дел", "delete"),
    "warn": ("warn", "варн", "варнуть", "пред", "предупреждение", "предупредить"),
    "unwarn": ("unwarn", "разварн", "анварн", "снять варн", "снять пред"),
    "warns": ("warns", "варны", "преды", "предупреждения"),
    "trust": ("trust", "доверие", "доверять", "+доверие"),
    "untrust": ("untrust", "недоверие", "-доверие", "убрать доверие"),
    "promote": ("promote", "назначить", "повысить", "дать ранг"),
    "demote": ("demote", "разжаловать", "понизить", "снять ранг"),
    "staff": ("staff", "ранги", "админы", "модераторы", "состав"),
    "rank": ("rank", "ранг", "мой ранг", "кто я"),
    "report": ("report", "репорт", "жалоба", "пожаловаться"),
    "banlist": ("banlist", "банлист", "бан-лист", "бан лист", "баны", "забаненные"),
    "mutelist": ("mutelist", "мутлист", "мут-лист", "мут лист", "муты", "замьюченные", "замученные"),
    "warnlist": ("warnlist", "предлист", "пред-лист", "пред лист", "варнлист", "варн-лист", "варн лист"),
    "add": ("add", "добавить", "доб", "вернуть", "пригласить", "invite"),
    "amnesty": ("amnesty", "амнистия", "разбанить всех", "разбан всех"),
}
_LOOKUP = {alias: action for action, names in ALIASES.items() for alias in names}

# «понизить» — на ступень (или до указанного ранга), «снять ранг» — совсем.
STEP_DOWN = {"понизить"}
# Какое право нужно самому боту в Telegram.
BOT_RIGHT = {
    "mute": "restrict", "unmute": "restrict", "ban": "restrict", "unban": "restrict", "kick": "restrict",
    "del": "delete", "warn": "restrict",
}
# Действия, которые нельзя применять к администраторам Telegram (Telegram не даст).
PUNISHING = {"mute", "ban", "kick", "warn"}

FOREVER = 0
MUTE_DEFAULT = 3600  # «мут» без срока — на час
BAN_DEFAULT = FOREVER  # «бан» без срока — навсегда
MIN_SECONDS = 60
WARN_DEFAULT = 30 * 86400  # предупреждение без срока действует 30 дней
WARN_MIN = 3600
WARN_MAX = 365 * 86400
MAX_SECONDS = 366 * 86400  # дольше Telegram считает «навсегда»

_MINUTE = ("м", "мин", "минута", "минуты", "минут", "минуту", "m", "min", "mins", "minute", "minutes")
_HOUR = ("ч", "час", "часа", "часов", "h", "hr", "hour", "hours")
_DAY = ("д", "дн", "день", "дня", "дней", "сут", "суток", "сутки", "d", "day", "days")
_WEEK = ("н", "нед", "неделя", "недели", "недель", "неделю", "w", "week", "weeks")
_SECOND = ("с", "сек", "секунд", "секунды", "секунду", "s", "sec")
_UNITS = {u: size for units, size in ((_SECOND, 1), (_MINUTE, 60), (_HOUR, 3600), (_DAY, 86400), (_WEEK, 604800))
          for u in units}
_FOREVER_WORDS = {"навсегда", "forever", "perm", "вечно", "0"}
_DURATION = re.compile(r"^(\d{1,4})([a-zа-я]*)\.?$")
_USER_ID = re.compile(r"^\d{5,}$")
_USERNAME = re.compile(r"^@[A-Za-z][A-Za-z0-9_]{3,31}$")


@dataclass
class ModCommand:
    action: str
    explicit: bool  # с префиксом / ! .
    hint: bool = False  # «мут?» — показать подсказку
    username: str | None = None
    user_id: int | None = None
    duration: int | None = None  # секунды, 0 — навсегда, None — по умолчанию
    reason: str = ""
    rank_text: str = ""  # для «назначить» / «понизить»
    word: str = ""  # как написана команда: «повысить», «понизить»…


def parse_duration(tokens: list[str], bare_hours: bool = True) -> tuple[int | None, int]:
    """(секунды или None, сколько токенов занято). Число без единицы — часы
    (если bare_hours=False — это не срок). «на» перед сроком можно писать: «на 7 дней»."""
    if tokens and tokens[0].lower() == "на":
        seconds, used = parse_duration(tokens[1:], bare_hours)
        return (seconds, used + 1) if used else (None, 0)
    if not tokens:
        return None, 0
    first = tokens[0].lower().rstrip(",")
    if first in _FOREVER_WORDS:
        return (FOREVER, 1) if bare_hours or first != "0" else (None, 0)
    m = _DURATION.match(first)
    if not m:
        return None, 0
    value, unit = int(m.group(1)), m.group(2)
    used = 1
    if not unit and len(tokens) > 1:
        nxt = tokens[1].lower().rstrip(".,")
        if nxt in _UNITS:
            unit, used = nxt, 2
    if not unit:
        if not bare_hours:
            return None, 0
        unit = "ч"
    if unit not in _UNITS:
        return None, 0
    return value * _UNITS[unit], used


def clamp_duration(seconds: int) -> int:
    if seconds == FOREVER or seconds > MAX_SECONDS:
        return FOREVER
    return max(seconds, MIN_SECONDS)


def _plural(n: int, forms: tuple[str, str, str]) -> str:
    if n % 10 == 1 and n % 100 != 11:
        return forms[0]
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return forms[1]
    return forms[2]


def format_duration(seconds: int) -> str:
    if seconds == FOREVER:
        return "навсегда"
    for size, names in ((86400, ("день", "дня", "дней")), (3600, ("час", "часа", "часов"))):
        if seconds % size == 0:
            n = seconds // size
            return f"на {n} {_plural(n, names)}"
    n = max(1, seconds // 60)
    return f"на {n} {_plural(n, ('минуту', 'минуты', 'минут'))}"


def _head(tokens: list[str], bot_username: str) -> tuple[str | None, int, bool, bool]:
    """(действие, сколько слов заняла команда, explicit, hint)."""
    first = tokens[0]
    explicit = first[0] in "/!."
    if explicit:
        first = first[1:]
    hint = False
    if first.endswith("?"):
        first, hint = first.rstrip("?"), True
    if "@" in first:  # /mute@botname
        first, _, mentioned = first.partition("@")
        if mentioned.lower() != bot_username.lower():
            return None, 0, explicit, hint
    first = first.lower()
    if len(tokens) > 1:
        second = tokens[1].lower()
        two = f"{first} {second.rstrip('?')}"
        if two in _LOOKUP:
            return _LOOKUP[two], 2, explicit, hint or second.endswith("?")
    return _LOOKUP.get(first), 1, explicit, hint


def parse(text: str | None, bot_username: str) -> ModCommand | None:
    if not text or not text.strip():
        return None
    tokens = text.split()
    action, used, explicit, hint = _head(tokens, bot_username)
    if action is None:
        return None
    rest = tokens[used:]
    if rest and rest[0] == "?":  # «мут ?»
        hint, rest = True, rest[1:]
    word = tokens[0].lstrip("/!.").split("@")[0].rstrip("?").lower()
    cmd = ModCommand(action=action, explicit=explicit, hint=hint, word=word)
    if hint:
        return cmd
    # Адресат может стоять где угодно среди первых слов: «назначить модератором @user».
    for i, tok in enumerate(rest[:3]):
        if _USERNAME.match(tok):
            cmd.username = tok[1:]
        elif _USER_ID.match(tok):
            cmd.user_id = int(tok)
        else:
            continue
        rest = rest[:i] + rest[i + 1:]
        break
    if action in ("mute", "ban", "warn"):
        seconds, n = parse_duration(rest, bare_hours=action != "warn")
        if n:
            cmd.duration, rest = seconds, rest[n:]
    if action == "promote" or word in STEP_DOWN:
        cmd.rank_text = " ".join(rest)
        return cmd
    cmd.reason = " ".join(rest)[:200]
    return cmd
