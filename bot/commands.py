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
    CommandSpec("start", (), "Главное меню", "private"),
    CommandSpec("help", ("справка", "помощь"), "Справка и поиск", "all"),
    CommandSpec("me", ("profile", "профиль", "я"), "Мой профиль", "private"),
    CommandSpec("a", (), "Панель разработчика", "private", owner_only=True),
    CommandSpec("settings", ("panel", "админка", "настройки"), "Настройки группы", "all"),
    CommandSpec("setup", ("groups", "группы"), "Управление группами", "private"),
    CommandSpec("multibot", (), "Мои мультиботы", "private"),
    CommandSpec("buy", (), "Купить Luna", "private"),
    CommandSpec("status", ("stats", "статус"), "Состояние защиты", "all"),
    CommandSpec("cancel", ("отмена",), "Отменить действие", "private"),
    CommandSpec("rights", ("пк", "права", "доступ", "perms", "rights"), "Права команд", "group"),
    CommandSpec("all", ("алл", "everyone"), "Позвать всех", "group"),
    CommandSpec("admin", ("админ",), "Владелец бота", "private", owner_only=True),
    CommandSpec("backup", ("бэкап",), "Копия базы", "private", owner_only=True),
    CommandSpec("ping", ("пинг",), "Проверка связи", "all"),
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
