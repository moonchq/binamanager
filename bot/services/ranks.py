"""Ранги модерации и права.

  Владелец            создатель группы в Telegram, не меняется
  Заместитель         всё, что может владелец, в том числе настройки бота
  Главный админ       все команды, амнистия, назначает админов и модераторов (настроек нет)
  Администратор       мут, бан, кик, удаление, варны, доверенные; назначает модераторов
  Модератор           мут до 1 суток, размут, удаление, варны

Ранги — внутренние: модератору не нужны права администратора Telegram,
команду выполняет бот (у бота самого права в группе должны быть).
Администраторы Telegram без назначенного ранга — «Администратор».
Владелец бота (OWNER_IDS) в группах — обычный участник: его можно наказать
и понизить. Но с себя он снимает мут, бан и варны и сам меняет себе ранг
(см. handlers/selfcare.py).

Действовать можно только на тех, у кого ранг ниже, и назначать только ранги
ниже своего (владелец и заместитель — вплоть до заместителя)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from enum import IntEnum

from ..repository import Repository
from .permissions import Permissions


class Rank(IntEnum):
    NONE = 0
    MODERATOR = 1
    ADMIN = 2
    HEAD = 3
    DEPUTY = 4
    OWNER = 5


TITLES = {
    Rank.NONE: "Участник",
    Rank.MODERATOR: "Модератор",
    Rank.ADMIN: "Администратор",
    Rank.HEAD: "Главный администратор",
    Rank.DEPUTY: "Заместитель",
    Rank.OWNER: "Владелец",
}

# Минимальный ранг для действия.
REQUIRED: dict[str, Rank] = {
    "mute": Rank.MODERATOR,
    "unmute": Rank.MODERATOR,
    "del": Rank.MODERATOR,
    "warn": Rank.MODERATOR,
    "unwarn": Rank.MODERATOR,
    "warns": Rank.NONE,
    "ban": Rank.ADMIN,
    "unban": Rank.ADMIN,
    "kick": Rank.ADMIN,
    "marriage": Rank.NONE,
    "marriage_manage": Rank.ADMIN,
    "kick_inactive": Rank.DEPUTY,
    "kick_active": Rank.DEPUTY,
    "kick_new": Rank.DEPUTY,
    "pin": Rank.ADMIN,
    "unpin": Rank.ADMIN,
    "rules": Rank.ADMIN,
    "trust": Rank.ADMIN,
    "untrust": Rank.ADMIN,
    "promote": Rank.ADMIN,
    "demote": Rank.ADMIN,
    "staff": Rank.NONE,
    "rank": Rank.NONE,
    "report": Rank.NONE,
    # Списки видят те, кто может так наказывать: банлист — кто банит, мутлист — кто мутит.
    "banlist": Rank.ADMIN,
    "mutelist": Rank.MODERATOR,
    "warnlist": Rank.MODERATOR,
    "amnesty": Rank.HEAD,
    "add": Rank.MODERATOR,  # забаненного вернуть — только тот, кто может разбанить (ADMIN)
    "settings": Rank.DEPUTY,  # менять что-то в боте — только заместитель и владелец
    "status": Rank.ADMIN,
    "all": Rank.ADMIN,  # упомянуть всех
    "perms": Rank.DEPUTY,  # менять права («доступ»)
}

# Что можно перенастроить командой «доступ»: ключ → (действия, название, как ещё написать).
# Парные действия (мут/размут, бан/разбан…) меняются вместе.
PERMS: dict[str, tuple[tuple[str, ...], str, tuple[str, ...]]] = {
    "mute": (("mute", "unmute"), "Мут и размут", ("мут", "размут", "mute")),
    "ban": (("ban", "unban"), "Бан и разбан", ("бан", "разбан", "ban")),
    "marriage": (
        ("marriage", "marry", "divorce", "wed_accept", "marriage_extend"),
        "Брак и развод",
        ("брак", "развод", "marriage", "marry"),
    ),
    "marriage_manage": (("marriage_manage",), "Управление браками", ("управление браками", "marriage_manage")),
    "kick": (("kick",), "Кик", ("кик", "kick")),
    "kick_inactive": (("kick_inactive",), "Кик неактив", ("кик неактив", "kick_inactive")),
    "kick_active": (("kick_active",), "Кик актив", ("кик актив", "kick_active")),
    "kick_new": (("kick_new",), "Кик новичков", ("кик новичков", "kick_new")),
    "pin": (("pin", "unpin"), "Закрепы", ("закреп", "закрепить", "открепить", "pin", "unpin")),
    "rules": (("rules", "clear_rules"), "Изменение правил", ("правила", "установка правил", "rules")),
    "del": (("del",), "Удаление сообщений", ("удалить", "удаление", "del")),
    "warn": (("warn", "unwarn"), "Предупреждения", ("пред", "преды", "варн", "варны", "warn")),
    "trust": (("trust", "untrust"), "Доверенные", ("доверие", "доверенные", "trust")),
    "promote": (("promote", "demote"), "Назначать ранги", ("ранг", "ранги", "повысить", "понизить", "promote")),
    "add": (("add",), "Вернуть участника", ("вернуть", "добавить", "add")),
    "mutelist": (("mutelist",), "Мутлист", ("мутлист", "mutelist")),
    "banlist": (("banlist",), "Банлист", ("банлист", "banlist")),
    "warnlist": (("warnlist",), "Предлист", ("предлист", "варнлист", "warnlist")),
    "amnesty": (("amnesty",), "Амнистия", ("амнистия", "amnesty")),
    "all": (("all",), "Упомянуть всех", ("all", "алл", "олл", "все")),
    "status": (("status",), "Статус группы", ("статус", "status")),
    "settings": (("settings",), "Настройки бота", ("настройки", "панель", "settings")),
    "perms": (("perms",), "Менять права (доступ)", ("доступ", "права", "perms")),
}
PERM_BY_WORD = {w: key for key, (_, _, words) in PERMS.items() for w in words}
PERM_OF_ACTION = {a: key for key, (actions, _, _) in PERMS.items() for a in actions}
PERM_NUMBERS = {"0": Rank.NONE, "1": Rank.MODERATOR, "2": Rank.ADMIN, "3": Rank.HEAD, "4": Rank.DEPUTY, "5": Rank.OWNER}


def parse_perms(raw: str | None) -> dict[str, Rank]:
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    return {
        k: Rank(v)
        for k, v in data.items()
        if k in PERMS
        and type(v) is int
        and (Rank.MODERATOR <= v <= Rank.OWNER or (v == Rank.NONE and default_of(k) == Rank.NONE))
    }


def dump_perms(perms: dict[str, Rank]) -> str | None:
    return json.dumps({k: int(v) for k, v in sorted(perms.items())}) if perms else None


def default_of(key: str) -> Rank:
    return REQUIRED[PERMS[key][0][0]]


MODERATOR_MAX_MUTE = 86400  # модератор мутит не больше чем на сутки


def power(rank: Rank) -> Rank:
    """Заместитель действует с правами владельца."""
    return Rank.OWNER if rank == Rank.DEPUTY else rank


def can_act_on(actor: Rank, target: Rank) -> bool:
    return power(actor) > target


def can_assign(actor: Rank, new_rank: Rank) -> bool:
    return Rank.MODERATOR <= new_rank <= Rank.DEPUTY and new_rank < power(actor)


# «повысить 2» — ранг цифрой.
BY_NUMBER = {"1": Rank.MODERATOR, "2": Rank.ADMIN, "3": Rank.HEAD, "4": Rank.DEPUTY}


def parse_rank(text: str) -> Rank | None:
    t = text.strip().lower().replace("ё", "е")
    if not t:
        return None
    if t in BY_NUMBER:
        return BY_NUMBER[t]
    if t in ("ст", "ст.") or t.startswith(("ст ", "ст.", "глав", "head", "гладм", "старш")):
        return Rank.HEAD
    if t.startswith(("зам", "deput", "заместит")):
        return Rank.DEPUTY
    if t.startswith(("модер", "mod")):
        return Rank.MODERATOR
    if t.startswith(("адм", "admin")):
        return Rank.ADMIN
    return None


@dataclass(frozen=True)
class StaffMember:
    user_id: int
    name: str
    rank: Rank
    username: str | None = None


class Ranks:
    def __init__(self, repo: Repository, perms: Permissions) -> None:
        self.repo = repo
        self.perms = perms

    async def of(self, chat_id: int, user_id: int, fresh: bool = False) -> Rank:
        info = await self.perms.member(chat_id, user_id, fresh=fresh)
        if info is not None and info.status == "creator":
            return Rank.OWNER
        return self.resolve(info, await self.repo.get_rank(chat_id, user_id))

    @staticmethod
    def resolve(info, stored: int | None) -> Rank:
        if info is not None and info.status == "creator":
            return Rank.OWNER
        if stored is not None:
            return Rank(min(stored, Rank.DEPUTY))
        if info is not None and info.is_admin:
            return Rank.ADMIN
        return Rank.NONE

    async def overrides(self, chat_id: int) -> dict[str, Rank]:
        group = await self.repo.get_group(chat_id)
        return parse_perms(group.perms if group else None)

    async def required(self, chat_id: int, action: str) -> Rank:
        """Минимальный ранг для действия в этой группе: своё («доступ») или по умолчанию."""
        key = PERM_OF_ACTION.get(action)
        if key is not None:
            own = (await self.overrides(chat_id)).get(key)
            if own is not None:
                return own
        return REQUIRED[action]

    async def allowed(self, chat_id: int, user_id: int, action: str, fresh: bool = True) -> bool:
        return await self.of(chat_id, user_id, fresh=fresh) >= await self.required(chat_id, action)

    async def staff(self, chat_id: int) -> list[StaffMember]:
        """Состав группы: владелец, администраторы Telegram и назначенные в боте."""
        stored = {r.user_id: r for r in await self.repo.list_ranks(chat_id, include_removed=True)}
        people: dict[int, StaffMember] = {}
        for a in await self.perms.gw.list_admins(chat_id):
            if a.is_bot:
                continue
            if a.status == "creator":
                people[a.user_id] = StaffMember(a.user_id, a.name, Rank.OWNER, a.username)
            elif a.user_id in stored:
                row = stored[a.user_id]
                if row.rank > 0:
                    people[a.user_id] = StaffMember(a.user_id, a.name, Rank(min(row.rank, Rank.DEPUTY)), a.username)
            else:
                people[a.user_id] = StaffMember(a.user_id, a.name, Rank.ADMIN, a.username)
        for uid, row in stored.items():
            if uid not in people and row.rank > 0:
                people[uid] = StaffMember(
                    uid, row.name or f"ID {uid}", Rank(min(row.rank, Rank.DEPUTY)), await self.repo.username_of(uid)
                )
        return sorted(people.values(), key=lambda m: -m.rank)
