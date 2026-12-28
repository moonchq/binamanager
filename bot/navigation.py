"""Единый реестр навигации: главное меню и пользовательские разделы.

Клавиатуры, команды и тесты берут подписи и порядок отсюда, чтобы не
дублировать список разделов в разных модулях.
"""

from __future__ import annotations

from dataclasses import dataclass

MAIN_GROUPS = "Мои группы"
MAIN_MULTIBOT = "Мультибот"
MAIN_PROFILE = "Профиль"
MAIN_BUY = "Купить Luna"
MAIN_HELP = "Помощь"


@dataclass(frozen=True, slots=True)
class NavItem:
    key: str
    label: str
    command: str
    icon: str


MAIN_MENU: tuple[NavItem, ...] = (
    NavItem("groups", MAIN_GROUPS, "/setup", "SHIELD"),
    NavItem("multibot", MAIN_MULTIBOT, "/multibot", "GEAR"),
    NavItem("profile", MAIN_PROFILE, "/me", "PERSON"),
    NavItem("buy", MAIN_BUY, "/buy", "BADGE"),
    NavItem("help", MAIN_HELP, "/help", "INFO"),
)

MAIN_LABELS: tuple[str, ...] = tuple(item.label for item in MAIN_MENU)
