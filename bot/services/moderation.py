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

from ..commands import BY_NAME, EXPLICIT_ONLY, match

MOD_ACTIONS = (
    "mute",
    "unmute",
    "ban",
    "unban",
    "kick",
    "del",
    "warn",
    "unwarn",
    "warns",
    "trust",
    "untrust",
    "promote",
    "demote",
    "staff",
    "rank",
    "report",
    "banlist",
    "mutelist",
    "warnlist",
    "add",
    "amnesty",
)
ALIASES = {name: (name, *BY_NAME[name].aliases) for name in MOD_ACTIONS}
_LOOKUP = {alias: action for action, names in ALIASES.items() for alias in names}

# «понизить» — на ступень (или до указанного ранга), «снять ранг» — совсем.
STEP_DOWN = {"понизить", "понижение", "down"}
# Какое право нужно самому боту в Telegram.
BOT_RIGHT = {
    "mute": "restrict",
    "unmute": "restrict",
    "ban": "restrict",
    "unban": "restrict",
    "kick": "restrict",
    "del": "delete",
    "warn": "restrict",
}
# Действия, которые нельзя применять к администраторам Telegram (Telegram не даст).
PUNISHING = {"mute", "ban", "kick", "warn"}

FOREVER = 0
MUTE_DEFAULT = 3600  # «мут» без срока — на час
BAN_DEFAULT = FOREVER  # «бан» без срока — навсегда
MIN_SECONDS = 30
WARN_DEFAULT = 30 * 86400  # предупреждение без срока действует 30 дней
WARN_MIN = 3600
WARN_MAX = 365 * 86400
MAX_SECONDS = 366 * 86400  # дольше Telegram считает «навсегда»

_MINUTE = ("м", "мин", "минута", "минуты", "минут", "минуту", "m", "min", "mins", "minute", "minutes")
_HOUR = ("ч", "час", "часа", "часов", "h", "hr", "hour", "hours")
_DAY = ("д", "дн", "день", "дня", "дней", "сут", "суток", "сутки", "d", "day", "days")
_WEEK = ("н", "нед", "неделя", "недели", "недель", "неделю", "w", "week", "weeks")
_SECOND = ("с", "сек", "секунд", "секунды", "секунду", "s", "sec")
_UNITS = {
    u: size
    for units, size in ((_SECOND, 1), (_MINUTE, 60), (_HOUR, 3600), (_DAY, 86400), (_WEEK, 604800))
    for u in units
}
_FOREVER_WORDS = {"навсегда", "forever", "perm", "вечно", "бессрочно", "permanent"}
_DURATION = re.compile(r"^(\d{1,4})([a-zа-я]*)\.?$")
_USER_ID = re.compile(r"^[1-9]\d{4,15}$")
_USERNAME = re.compile(r"^@[A-Za-z][A-Za-z0-9_]{3,31}$")


@dataclass
class ModCommand:
    action: str
    explicit: bool  # с префиксом / ! .
    error: str = ""
    hint: bool = False  # «мут?» — показать подсказку
    username: str | None = None
    user_id: int | None = None
    duration: int | None = None  # секунды, 0 — навсегда, None — по умолчанию
    reason: str = ""
    rank_text: str = ""  # для «назначить» / «понизить»
    word: str = ""  # как написана команда: «повысить», «понизить»…


_PART = re.compile(r"(\d{1,8})([а-яa-z]+)")
_BAD_TIME = re.compile(r"^[+−-]?[0-9]")
INVALID_TIME = "Проверьте срок. Для мута и бана — от 40 секунд до 366 дней, для предупреждения — от часа до 365 дней."


def parse_duration(tokens: list[str], bare_hours: bool = True) -> tuple[int | None, int]:
    if not tokens:
        return None, 0
    i = int(tokens[0].lower() == "на")
    start = i
    total = 0
    while i < len(tokens):
        word = tokens[i].lower().rstrip(".,")
        if word in _FOREVER_WORDS and i == start:
            return FOREVER, i + 1
        if word.isdecimal() and len(word) <= 8:
            unit = tokens[i + 1].lower().rstrip(".,") if i + 1 < len(tokens) else ""
            if unit in _UNITS:
                word += unit
                i += 1
            elif bare_hours and i == start and len(word) < 5:
                word += "ч"
            else:
                break
        pos = 0
        while pos < len(word):
            part = _PART.match(word, pos)
            if not part or part[2] not in _UNITS:
                break
            if int(part[1]) == 0:
                return None, 0
            total += int(part[1]) * _UNITS[part[2]]
            pos = part.end()
        if not pos:
            break
        if pos != len(word):
            return None, 0
        i += 1
    return (total, i) if total and i > start else (None, 0)


def clamp_duration(seconds: int) -> int:
    if seconds > MAX_SECONDS or seconds < 0:
        raise ValueError(INVALID_TIME)
    if seconds == FOREVER:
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
    if seconds % 60:
        return f"на {seconds} {_plural(seconds, ('секунду', 'секунды', 'секунд'))}"
    for size, names in ((86400, ("день", "дня", "дней")), (3600, ("час", "часа", "часов"))):
        if seconds % size == 0:
            n = seconds // size
            return f"на {n} {_plural(n, names)}"
    n = max(1, seconds // 60)
    return f"на {n} {_plural(n, ('минуту', 'минуты', 'минут'))}"


def parse(text: str | None, bot_username: str) -> ModCommand | None:
    matched = match(text or "", bot_username)
    if not matched:
        return None
    spec, prefix, word, hint, tail = matched
    action = spec.name
    if action not in ALIASES or (not prefix and word in EXPLICIT_ONLY and not hint):
        return None
    cmd = ModCommand(action=action, explicit=bool(prefix), hint=hint or tail == "?", word=word)
    if cmd.hint:
        return cmd
    rest = tail.split()
    for i, tok in enumerate(rest[:3]):
        if not (_USERNAME.fullmatch(tok) or _USER_ID.fullmatch(tok)):
            continue
        if cmd.username or cmd.user_id:
            cmd.error = "Укажите только одного участника."
            return cmd
        if tok.startswith("@"):
            cmd.username = tok[1:]
        else:
            cmd.user_id = int(tok)
        tail = tail.replace(tok, "", 1).strip()
    rest = tail.split()
    if action in ("mute", "ban", "warn"):
        warn = action == "warn"
        seconds, n = parse_duration(rest, bare_hours=not warn)
        if n and seconds is not None:
            cmd.duration = seconds
            if (warn and not WARN_MIN <= seconds <= WARN_MAX) or (
                not warn and seconds and not MIN_SECONDS <= seconds <= MAX_SECONDS
            ):
                cmd.error = INVALID_TIME
            tail = tail.split(maxsplit=n)[-1] if n < len(rest) else ""
        left = tail.lower().removeprefix("на ").lstrip().split()
        if left and ((_BAD_TIME.match(left[0]) and not (warn and left[0].isdecimal())) or left[0] in _FOREVER_WORDS):
            cmd.error = INVALID_TIME
    if action == "promote" or word in STEP_DOWN:
        cmd.rank_text = tail
    else:
        cmd.reason = tail[:200]
    return cmd
