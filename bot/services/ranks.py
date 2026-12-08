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

from enum import IntEnum

from dataclasses import dataclass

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
    "mute": Rank.MODERATOR, "unmute": Rank.MODERATOR, "del": Rank.MODERATOR,
    "warn": Rank.MODERATOR, "unwarn": Rank.MODERATOR, "warns": Rank.NONE,
    "ban": Rank.ADMIN, "unban": Rank.ADMIN, "kick": Rank.ADMIN,
    "trust": Rank.ADMIN, "untrust": Rank.ADMIN,
    "promote": Rank.ADMIN, "demote": Rank.ADMIN,
    "staff": Rank.NONE, "rank": Rank.NONE, "report": Rank.NONE,
    # Списки видят те, кто может так наказывать: банлист — кто банит, мутлист — кто мутит.
    "banlist": Rank.ADMIN, "mutelist": Rank.MODERATOR, "warnlist": Rank.MODERATOR, "amnesty": Rank.HEAD,
    "add": Rank.MODERATOR,  # забаненного вернуть — только тот, кто может разбанить (ADMIN)
    "settings": Rank.DEPUTY,  # менять что-то в боте — только заместитель и владелец
    "status": Rank.ADMIN,
}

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
        stored = await self.repo.get_rank(chat_id, user_id)
        if stored is not None:
            return Rank(min(stored, Rank.DEPUTY))
        if info is not None and info.is_admin:
            return Rank.ADMIN
        return Rank.NONE

    async def allowed(self, chat_id: int, user_id: int, action: str, fresh: bool = True) -> bool:
        return await self.of(chat_id, user_id, fresh=fresh) >= REQUIRED[action]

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
                people[uid] = StaffMember(uid, row.name or f"ID {uid}", Rank(min(row.rank, Rank.DEPUTY)),
                                          await self.repo.username_of(uid))
        return sorted(people.values(), key=lambda m: -m.rank)
