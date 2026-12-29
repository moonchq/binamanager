"""Реестр команд бота.

Один источник правды для меню Telegram, справки и текстовых алиасов.
Сами обработчики по-прежнему живут в своих роутерах: здесь только имена,
алиасы и короткие описания, чтобы не дублировать списки по проекту.
"""

from __future__ import annotations

from dataclasses import dataclass

from aiogram.types import BotCommand


@dataclass(frozen=True, slots=True)
class CommandSpec:
    name: str                 # каноническая команда без «/»
    aliases: tuple[str, ...]  # дополнительные команды и текстовые алиасы
    description: str
    scope: str                # private | group | all
    owner_only: bool = False


COMMANDS: tuple[CommandSpec, ...] = (
    # --- основные разделы ---
    CommandSpec("start", (), "Главное меню", "private"),
    CommandSpec("help", ("справка", "помощь"), "Справка и поиск по командам", "all"),
    CommandSpec("me", ("profile", "профиль", "я"), "Профиль и баланс Luna", "private"),
    CommandSpec("setup", ("groups", "группы"), "Мои группы и подключение", "all"),
    CommandSpec("multibot", ("bots", "мультиботы"), "Мои мультиботы", "private"),
    CommandSpec("buy", ("luna", "луна"), "Купить Luna за Telegram Stars", "private"),
    CommandSpec("settings", ("panel", "админка", "настройки"), "Настройки группы", "all"),
    CommandSpec("status", ("stats", "статус"), "Состояние защиты группы", "all"),
    CommandSpec("cancel", ("отмена",), "Отменить действие", "private"),
    CommandSpec("ping", ("пинг",), "Проверка связи", "all"),
    CommandSpec("link", ("ссылка", "ссылка на группу", "инвайт", "приглашение"), "Ссылка на группу", "all"),
    # --- закрытые команды владельца основного бота (не в меню Telegram) ---
    CommandSpec("a", (), "Панель создателя", "private", owner_only=True),
    CommandSpec("admin", ("админ",), "Админ-меню владельца", "private", owner_only=True),
    CommandSpec("backup", ("бэкап",), "Резервная копия базы", "private", owner_only=True),
    # --- модерация в группах ---
    CommandSpec("mute", ("мут", "мьют", "замутить", "замьютить", "заглушить", "ро"),
                "Запретить писать на время", "group"),
    CommandSpec("unmute", ("размут", "размутить", "анмут", "разглушить"),
                "Снять мут", "group"),
    CommandSpec("ban", ("бан", "забанить", "блок"), "Забанить участника", "group"),
    CommandSpec("unban", ("разбан", "разбанить", "анбан", "разблок"),
                "Разбанить участника", "group"),
    CommandSpec("kick", ("кик", "кикнуть", "выгнать", "исключить"),
                "Исключить из группы с правом вернуться", "group"),
    CommandSpec("del", ("удалить", "дел", "delete"), "Удалить сообщение ответом", "group"),
    CommandSpec("warn", ("варн", "варнуть", "пред", "предупреждение", "предупредить"),
                "Выдать предупреждение", "group"),
    CommandSpec("unwarn", ("разварн", "анварн", "снять варн", "снять пред"),
                "Снять последнее предупреждение", "group"),
    CommandSpec("warns", ("варны", "преды", "предупреждения"),
                "Предупреждения участника", "group"),
    CommandSpec("report", ("репорт", "жалоба", "пожаловаться"),
                "Пожаловаться на сообщение", "group"),
    CommandSpec("staff", ("ранги", "админы", "модераторы", "состав"),
                "Состав модерации", "group"),
    CommandSpec("rank", ("ранг", "мой ранг", "кто я"), "Ранг и права участника", "all"),
    CommandSpec("promote", ("назначить", "повысить", "дать ранг"),
                "Назначить ранг", "group"),
    CommandSpec("demote", ("разжаловать", "понизить", "снять ранг"),
                "Понизить или снять ранг", "group"),
    CommandSpec("banlist", ("банлист", "бан-лист", "бан лист", "баны", "забаненные"),
                "Список забаненных", "group"),
    CommandSpec("mutelist", ("мутлист", "мут-лист", "мут лист", "муты", "замьюченные", "замученные"),
                "Список замьюченных", "group"),
    CommandSpec("warnlist", ("предлист", "пред-лист", "пред лист", "варнлист", "варн-лист", "варн лист"),
                "Список с предупреждениями", "group"),
    CommandSpec("amnesty", ("амнистия", "разбанить всех", "разбан всех"),
                "Разбанить всех из банлиста", "group"),
    CommandSpec("trust", ("доверие", "доверять", "+доверие", "доверить"),
                "Добавить в доверенные", "group"),
    CommandSpec("untrust", ("недоверие", "-доверие", "убрать доверие"),
                "Убрать из доверенных", "group"),
    CommandSpec("add", ("добавить", "доб", "вернуть", "пригласить", "invite"),
                "Вернуть участника по ссылке", "group"),
    CommandSpec("rights", ("пк", "права", "доступ", "perms"),
                "Права команд по рангам", "group"),
    CommandSpec("all", ("алл", "everyone"), "Позвать всех участников", "group"),
)

BY_NAME = {c.name: c for c in COMMANDS}


def _bot_commands(scope: str) -> list[BotCommand]:
    """Команды для меню Telegram: только латиница, без владельческих."""
    return [
        BotCommand(command=c.name, description=c.description)
        for c in COMMANDS
        if c.scope in (scope, "all") and not c.owner_only
    ]


PRIVATE_BOT_COMMANDS = _bot_commands("private")
GROUP_BOT_COMMANDS = _bot_commands("group")


def aliases_of(name: str) -> tuple[str, ...]:
    return BY_NAME[name].aliases


def find(alias: str) -> CommandSpec | None:
    """Найти команду по имени или алиасу (для справки и подсказок)."""
    key = (alias or "").strip().lower().lstrip("/!.")
    if not key:
        return None
    head = key.split()[0]
    if head in BY_NAME:
        return BY_NAME[head]
    for spec in COMMANDS:
        if key == spec.name or key in spec.aliases:
            return spec
        if head in spec.aliases:
            return spec
    return None
