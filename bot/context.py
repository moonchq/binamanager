"""Контейнер сервисов, который передаётся в обработчики как `app`."""

from __future__ import annotations

from dataclasses import dataclass

from .repository import Repository
from .services.antiflood import FloodTracker
from .services.captcha import CaptchaService
from .services.guard import GroupGuard
from .services.permissions import Permissions
from .services.subscription import SubscriptionService
from .telegram_gateway import Gateway


@dataclass
class AppContext:
    repo: Repository
    gw: Gateway
    perms: Permissions
    subs: SubscriptionService
    flood: FloodTracker
    captcha: CaptchaService
    guard: GroupGuard

    @property
    def bot_username(self) -> str:
        return self.gw.bot_username


def build_context(
    repo: Repository,
    gw: Gateway,
    sub_ttl: int = 30,
    sub_negative_ttl: int = 3,
    owner_ids: frozenset[int] = frozenset(),
) -> AppContext:
    perms = Permissions(gw, owner_ids=owner_ids)
    subs = SubscriptionService(repo, gw, positive_ttl=sub_ttl, negative_ttl=sub_negative_ttl)
    flood = FloodTracker()
    captcha = CaptchaService(repo, gw)
    guard = GroupGuard(repo, gw, subs, perms, flood, captcha)
    return AppContext(repo=repo, gw=gw, perms=perms, subs=subs, flood=flood, captcha=captcha, guard=guard)
