"""Контейнер сервисов, который передаётся в обработчики как `app`."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .services.multibots import MultiBotManager
    from .services.stars import StarPayments

import time
from dataclasses import dataclass, field
from pathlib import Path

from .repository import Repository
from .services.adfilter import AdFilter
from .services.antiflood import FloodTracker
from .services.cache import TTLCache
from .services.captcha import CaptchaService
from .services.duels import DuelService
from .services.guard import GroupGuard
from .services.journal import Journal
from .services.mentions import MentionService
from .services.permissions import Permissions
from .services.punishments import PunishmentEngine
from .services.ranks import Ranks
from .services.reports import Reports
from .services.secretbox import TokenCipher, build_cipher
from .services.speech import SpeechToText
from .services.subscription import SubscriptionService
from .services.tidy import Tidy
from .services.vision import VisionModerator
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
    tidy: Tidy = field(default=None)  # type: ignore[assignment]
    ranks: Ranks = field(default=None)  # type: ignore[assignment]
    journal: Journal = field(default=None)  # type: ignore[assignment]
    reports: Reports = field(default=None)  # type: ignore[assignment]
    ads: AdFilter = field(default=None)  # type: ignore[assignment]
    punishments: PunishmentEngine = field(default=None)  # type: ignore[assignment]
    mentions: MentionService = field(default=None)  # type: ignore[assignment]
    cipher: TokenCipher | None = None  # шифрование токенов персональных ботов
    stars: StarPayments | None = field(default=None, repr=False)
    panel_owner_id: int = 0
    panel_bot_id: int = 0
    owner_confirm: TTLCache[tuple[str, tuple]] = field(default_factory=lambda: TTLCache(max_size=2000))
    main_bot_username: str = ""
    personal_subscription_until: int | None = None
    main_bot_id: int | None = None  # ID основного бота (для изоляции групп)
    dev_id: int | None = None  # фиксированный ID разработчика (только основной бот)
    multibots: MultiBotManager | None = None  # services.multibots.MultiBotManager
    help_url: str | None = None  # полная справка в Telegraph
    postgres_url: str | None = field(default=None, repr=False)
    db_path: Path | None = None  # файл SQLite — для «бэкап»
    speech: SpeechToText | None = None  # расшифровка голосовых; None — нет ключа STT_API_KEY
    vision: VisionModerator | None = None  # проверка картинок и видео на 18+; None — нет ключа OPENAI_API_KEY
    confirmations: TTLCache[str] = field(default_factory=lambda: TTLCache(max_size=5000))
    cleanup_plans: TTLCache[tuple[int, int, str, int, tuple[int, ...]]] = field(
        default_factory=lambda: TTLCache(max_size=1000)
    )
    detective_orders: TTLCache[tuple[int, int]] = field(default_factory=lambda: TTLCache(max_size=1000))
    marriage_offers: TTLCache[tuple[str, tuple[int, str], tuple[int, str]]] = field(
        default_factory=lambda: TTLCache(max_size=3000)
    )
    marriage_actions: TTLCache[tuple[str, int, int | None]] = field(default_factory=lambda: TTLCache(max_size=1000))
    member_actions: TTLCache[tuple] = field(default_factory=lambda: TTLCache(max_size=5000))
    updates: TTLCache[bool] = field(default_factory=TTLCache)
    started: float = field(default_factory=time.monotonic)  # для «пинг»: сколько работаю

    duels: DuelService = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self.duels = DuelService(self.repo.duels, self.repo.kv_get)
        if self.tidy is None:
            self.tidy = Tidy(self.gw)
        if self.ranks is None:
            self.ranks = Ranks(self.repo, self.perms)
        if self.journal is None:
            self.journal = Journal(self.repo, self.gw)
        if self.reports is None:
            self.reports = Reports()
        if self.ads is None:
            self.ads = AdFilter(self.repo)
        if self.punishments is None:
            self.punishments = PunishmentEngine(self.repo, self.gw, self.perms)
        if self.mentions is None:
            self.mentions = MentionService(self.repo)
        if self.cipher is None:
            try:
                self.cipher = build_cipher()
            except RuntimeError:
                self.cipher = None
        self.guard.journal = self.journal
        self.guard.punishments = self.punishments
        self.punishments.journal = self.journal

    @property
    def bot_username(self) -> str:
        return self.gw.bot_username

    @property
    def help_bot_username(self) -> str:
        return self.main_bot_username or self.bot_username


def build_context(
    repo: Repository,
    gw: Gateway,
    sub_ttl: int = 30,
    sub_negative_ttl: int = 3,
    owner_ids: frozenset[int] = frozenset(),
    vision=None,
    dev_id: int | None = None,
) -> AppContext:
    perms = Permissions(gw, owner_ids=owner_ids)
    subs = SubscriptionService(repo, gw, positive_ttl=sub_ttl, negative_ttl=sub_negative_ttl)
    flood = FloodTracker()
    captcha = CaptchaService(repo, gw)
    guard = GroupGuard(repo, gw, subs, perms, flood, captcha, vision=vision)
    return AppContext(
        repo=repo,
        gw=gw,
        perms=perms,
        subs=subs,
        flood=flood,
        captcha=captcha,
        guard=guard,
        ads=AdFilter(repo),
        vision=vision,
        dev_id=dev_id,
    )
