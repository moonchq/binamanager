"""Универсальная система наказаний для всех модерационных модулей.

Настройки хранятся отдельно для каждого нарушения и каждой группы
(таблица punishment_settings). Поддерживается «лестница» наказаний по номерам
нарушений первого, второго, третьего и последующих.

Движок сам:
  * проверяет доверенных и администраторов (их не наказываем);
  * не применяет наказание дважды за одно сообщение;
  * считает нарушения с учётом срока сброса счётчика;
  * проверяет права бота перед мутом/баном;
  * пишет понятную ошибку в журнал, если действие выполнить нельзя;
  * сохраняет историю нарушений в БД.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field

from .. import texts
from ..models import Group
from ..repository import Repository
from ..telegram_gateway import Gateway
from .cache import TTLCache
from .permissions import Permissions

log = logging.getLogger(__name__)

# Типы нарушений (ключи в БД).
VIOLATIONS: dict[str, str] = {
    "mat": "Мат",
    "nsfw": "18+ контент",
    "flood": "Спам и флуд",
    "ad": "Реклама",
    "other": "Другие нарушения",
}

# Действия.
ACTIONS: dict[str, str] = {
    "delete_only": "Только удалить сообщение",
    "warn": "Предупреждение",
    "mute": "Мут",
    "ban": "Бан",
    "delete_warn": "Удалить + предупреждение",
    "delete_mute": "Удалить + мут",
    "delete_ban": "Удалить + бан",
}
DELETE_ACTIONS = {"delete_only", "delete_warn", "delete_mute", "delete_ban"}
MUTE_ACTIONS = {"mute", "delete_mute"}
BAN_ACTIONS = {"ban", "delete_ban"}
WARN_ACTIONS = {"warn", "delete_warn"}

# Значения по умолчанию сохраняют прежнее поведение Bina.
DEFAULT_ACTIONS: dict[str, str] = {
    "mat": "delete_only",
    "nsfw": "delete_only",
    "flood": "delete_only",
    "ad": "delete_only",
    "other": "delete_only",
}

DUP_TTL = 300  # не наказывать дважды за одно сообщение


@dataclass(frozen=True)
class Level:
    action: str
    mute_duration: int = 3600
    ban_duration: int = 0
    warn_limit: int = 1


@dataclass(frozen=True)
class Rules:
    """Разобранные настройки наказаний для одной группы и вида нарушения."""

    enabled: bool
    levels: tuple[Level, ...]
    reset_interval: int = 0
    legacy: bool = False  # одиночное действие без лестницы

    def level_for(self, number: int) -> Level:
        """Уровень по его номеру в редакторе (1..N)."""
        if not self.levels:
            return Level("delete_only")
        index = min(max(number, 1), len(self.levels)) - 1
        return self.levels[index]

    def level_for_violation(self, number: int) -> Level:
        """Уровень для N-го нарушения с учётом warn_limit.

        warn_limit — сколько нарушений подряд покрывает уровень. По умолчанию 1:
        каждое нарушение переходит на следующий уровень. Если у предупреждения
        стоит 3, первые три нарушения дают пред, четвёртое — следующий уровень.
        """
        if not self.levels:
            return Level("delete_only")
        remaining = max(1, number)
        for level in self.levels:
            span = max(1, level.warn_limit)
            if remaining <= span:
                return level
            remaining -= span
        return self.levels[-1]


@dataclass
class Result:
    applied: bool = False
    skipped: bool = False
    protected: bool = False
    duplicate: bool = False
    deleted: bool = False
    warned: bool = False
    muted: bool = False
    banned: bool = False
    failed: bool = False
    action: str = ""
    violation_number: int = 0
    error: str = ""
    notes: list[str] = field(default_factory=list)

    @property
    def summary(self) -> str:
        parts = []
        if self.deleted:
            parts.append("сообщение удалено")
        if self.warned:
            parts.append("выдано предупреждение")
        if self.muted:
            parts.append("выдан мут")
        if self.banned:
            parts.append("выдан бан")
        if not parts:
            parts.append("без дополнительных действий")
        return ", ".join(parts)


def parse_levels(raw: str | None) -> tuple[Level, ...]:
    """JSON-лестница -> кортеж уровней. Битые данные игнорируются."""
    if not raw:
        return ()
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return ()
    if not isinstance(data, list):
        return ()
    levels: list[Level] = []
    for item in data[:20]:
        if not isinstance(item, dict):
            continue
        action = str(item.get("action") or "delete_only")
        if action not in ACTIONS:
            continue
        try:
            mute = max(0, int(item.get("mute_duration", 3600)))
            ban = max(0, int(item.get("ban_duration", 0)))
            warn = max(1, int(item.get("warn_limit", 1)))
        except (TypeError, ValueError):
            mute, ban, warn = 3600, 0, 1
        levels.append(Level(action, mute, ban, warn))
    return tuple(levels)


def dump_levels(levels: list[Level]) -> str | None:
    if not levels:
        return None
    return json.dumps(
        [
            {
                "action": lv.action,
                "mute_duration": lv.mute_duration,
                "ban_duration": lv.ban_duration,
                "warn_limit": lv.warn_limit,
            }
            for lv in levels
        ],
        ensure_ascii=False,
    )


def rules_from_setting(setting, kind: str) -> Rules:
    if setting is None:
        return Rules(enabled=True, levels=(Level(DEFAULT_ACTIONS.get(kind, "delete_only")),), legacy=True)
    levels = parse_levels(setting.levels)
    if levels:
        return Rules(
            enabled=bool(setting.enabled),
            levels=levels,
            reset_interval=max(0, int(setting.reset_interval or 0)),
            legacy=False,
        )
    level = Level(
        action=setting.action if setting.action in ACTIONS else DEFAULT_ACTIONS.get(kind, "delete_only"),
        mute_duration=max(0, int(setting.mute_duration or 0)),
        ban_duration=max(0, int(setting.ban_duration or 0)),
        warn_limit=max(1, int(setting.warn_limit or 1)),
    )
    return Rules(
        enabled=bool(setting.enabled),
        levels=(level,),
        reset_interval=max(0, int(setting.reset_interval or 0)),
        legacy=True,
    )


def describe_level(level: Level) -> str:
    name = ACTIONS.get(level.action, level.action)
    if level.action in MUTE_ACTIONS:
        return f"{name} на {_human(level.mute_duration)}"
    if level.action in BAN_ACTIONS:
        return f"{name} " + ("навсегда" if level.ban_duration == 0 else f"на {_human(level.ban_duration)}")
    if level.action in WARN_ACTIONS:
        return f"{name} ({level.warn_limit} до наказания)"
    return name


def _human(seconds: int) -> str:
    if seconds <= 0:
        return "навсегда"
    for size, names in (
        (86400, ("день", "дня", "дней")),
        (3600, ("час", "часа", "часов")),
        (60, ("минуту", "минуты", "минут")),
    ):
        if seconds >= size:
            n = max(1, round(seconds / size))
            return f"{n} {_plural(n, names)}"
    return f"{max(1, seconds)} сек"


def _plural(n: int, forms: tuple[str, str, str]) -> str:
    if n % 10 == 1 and n % 100 != 11:
        return forms[0]
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return forms[1]
    return forms[2]


class PunishmentEngine:
    def __init__(
        self, repo: Repository, gw: Gateway, perms: Permissions, journal=None, clock=time.time, mono=time.monotonic
    ) -> None:
        self.repo = repo
        self.gw = gw
        self.perms = perms
        self.journal = journal
        self._clock = clock
        self._dup: TTLCache[bool] = TTLCache(max_size=50_000, clock=mono)

    def _now(self) -> int:
        return int(self._clock())

    async def rules(self, group_id: int, kind: str) -> Rules:
        setting = await self.repo.get_punishment_setting(group_id, kind)
        return rules_from_setting(setting, kind)

    def _once(self, group_id: int, message_id: int, kind: str, reason: str = "") -> bool:
        """True — первое наказание за это сообщение (ставит метку).

        Причина входит в ключ: у фото и видео Telegram может переиспользовать
        message_id в тестах и при пересылке, а разные причины — разные нарушения.
        """
        key = (group_id, message_id, kind, reason.strip().lower()[:80])
        if self._dup.get(key):
            return False
        self._dup.set(key, True, DUP_TTL)
        return True

    async def apply(
        self,
        group: Group,
        user_id: int,
        user_name: str,
        message_id: int,
        kind: str,
        reason: str = "",
        *,
        protect: bool = True,
        delete: bool | None = None,
        already_deleted: bool = False,
    ) -> Result:
        result = Result()
        result.deleted = already_deleted
        rules = await self.rules(group.chat_id, kind)
        if not rules.enabled:
            result.skipped = True
            return result

        if protect:
            if await self.repo.is_trusted(group.chat_id, user_id):
                result.skipped = result.protected = True
                return result
            if await self.perms.is_admin(group.chat_id, user_id):
                result.skipped = result.protected = True
                return result

        if not self._once(group.chat_id, message_id, kind, reason):
            result.skipped = result.duplicate = True
            return result

        now = self._now()
        # Сброс счётчика по сроку: старые записи исключаются из подсчёта.
        number = await self.repo.count_violations(group.chat_id, user_id, kind, now) + 1
        level = rules.level_for_violation(number)
        result.action = level.action
        result.violation_number = number

        do_delete = delete if delete is not None else level.action in DELETE_ACTIONS
        if do_delete:
            result.deleted = await self.gw.delete_message(group.chat_id, message_id)
            if not result.deleted:
                await self._fail(
                    group,
                    user_id,
                    kind,
                    texts.PUNISH_REASON_DELETE_FAILED,
                    result,
                )

        if level.action in WARN_ACTIONS:
            await self._warn(group, user_id, user_name, kind, level, reason, result)
        elif level.action in MUTE_ACTIONS:
            await self._mute(group, user_id, user_name, kind, level, reason, now, result)
        elif level.action in BAN_ACTIONS:
            await self._ban(group, user_id, user_name, kind, level, reason, now, result)

        expires = now + rules.reset_interval if rules.reset_interval > 0 else None
        await self.repo.add_punishment_history(group.chat_id, user_id, kind, number, reason[:255], expires)
        await self.repo.add_punishment(
            group.chat_id,
            user_id,
            kind,
            reason[:255],
            level.mute_duration if level.action in MUTE_ACTIONS else None,
        )
        result.applied = result.deleted or result.warned or result.muted or result.banned
        await self._journal_result(group, user_id, user_name, kind, reason, result)
        return result

    async def _warn(
        self, group: Group, user_id: int, user_name: str, kind: str, level: Level, reason: str, result: Result
    ) -> None:
        await self.repo.add_warn(
            group.chat_id, user_id, self.gw.bot_id, reason or texts.VIOLATION_LABEL.get(kind, kind), user_name
        )
        result.warned = True

    async def _mute(
        self, group: Group, user_id: int, user_name: str, kind: str, level: Level, reason: str, now: int, result: Result
    ) -> None:
        if not await self._can("restrict", group, user_id, kind, texts.PUNISH_WHAT_MUTE, result):
            return
        seconds = level.mute_duration
        until = 0 if seconds <= 0 else now + seconds
        if not await self.gw.restrict(group.chat_id, user_id, until):
            await self._fail(group, user_id, kind, texts.PUNISH_REASON_MUTE_FAILED, result)
            return
        await self.repo.add_mute(group.chat_id, user_id, user_name, until, reason or kind, self.gw.bot_id)
        result.muted = True

    async def _ban(
        self, group: Group, user_id: int, user_name: str, kind: str, level: Level, reason: str, now: int, result: Result
    ) -> None:
        if not await self._can("restrict", group, user_id, kind, texts.PUNISH_WHAT_BAN, result):
            return
        seconds = level.ban_duration
        until = 0 if seconds <= 0 else now + seconds
        if not await self.gw.ban(group.chat_id, user_id, until):
            await self._fail(group, user_id, kind, texts.PUNISH_REASON_BAN_FAILED, result)
            return
        await self.repo.add_ban(group.chat_id, user_id, user_name, until, reason or kind, self.gw.bot_id)
        result.banned = True

    async def _can(self, right: str, group: Group, user_id: int, kind: str, what: str, result: Result) -> bool:
        info = await self.perms.bot_rights(group.chat_id)
        ok = bool(info and (info.can_restrict_members if right == "restrict" else info.can_delete_messages))
        if not ok:
            await self._fail(
                group,
                user_id,
                kind,
                f"{texts.PUNISH_CANNOT_GIVE}{what}{texts.PUNISH_REASON_NO_RESTRICT}",
                result,
            )
        return ok

    async def _fail(self, group: Group, user_id: int, kind: str, error: str, result: Result) -> None:
        result.failed = True
        result.error = error
        log.warning("Наказание %s в %s для %s: %s", kind, group.chat_id, user_id, error)
        await self._write_journal(group, texts.log_punish_error(kind, group.title, user_id, error))

    async def _journal_result(
        self, group: Group, user_id: int, user_name: str, kind: str, reason: str, result: Result
    ) -> None:
        text = texts.log_punish(
            kind,
            group.title,
            user_id,
            user_name,
            texts.VIOLATION_LABEL.get(kind, kind),
            result.summary,
            reason,
            result.violation_number,
        )
        await self._write_journal(group, text)

    async def _write_journal(self, group: Group, text: str) -> None:
        if self.journal is None:
            return
        try:
            await self.journal.write(group.chat_id, text)
        except Exception as e:  # noqa: BLE001 — журнал не должен ломать наказание
            log.info("Журнал наказаний недоступен: %s", type(e).__name__)
