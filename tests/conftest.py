from __future__ import annotations

from dataclasses import dataclass, field

import pytest

from bot.context import AppContext
from bot.database import create_engine, make_sessionmaker
from bot.repository import Repository
from bot.services.antiflood import FloodTracker
from bot.services.captcha import CaptchaService
from bot.services.guard import GroupGuard, Incoming
from bot.services.permissions import Permissions
from bot.services.subscription import SubscriptionService
from bot.telegram_gateway import ADMIN_STATUSES, MEMBER_STATUSES, AdminInfo, ChatUnavailable, MemberInfo

GROUP = -100111
GROUP2 = -100222
CHANNEL = -100900
CHANNEL2 = -100901
BOT_ID = 999
ADMIN = 1
USER = 42
OWNER = 7000000001


class FakeClock:
    def __init__(self, start: float = 1_700_000_000.0) -> None:
        self.t = start

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


@dataclass
class FakeGateway:
    """Имитация Bot API: статусы участников, журнал отправленного."""

    bot_id: int = BOT_ID
    bot_username: str = "testbot"
    statuses: dict[tuple[int, int], str] = field(default_factory=dict)
    unavailable: set[int] = field(default_factory=set)
    blocked_dm: set[int] = field(default_factory=set)
    sent: list[tuple[int, str, object]] = field(default_factory=list)
    deleted: list[tuple[int, int]] = field(default_factory=list)
    restricted: list[tuple[int, int, int]] = field(default_factory=list)
    unrestricted: list[tuple[int, int]] = field(default_factory=list)
    banned: list[tuple[int, int, int]] = field(default_factory=list)
    unbanned: list[tuple[int, int]] = field(default_factory=list)
    left_chats: list[int] = field(default_factory=list)
    ephemeral: list[tuple[int, int, str]] = field(default_factory=list)
    edited: list = field(default_factory=list)
    member_calls: int = 0
    sticker_titles: dict[str, str] = field(default_factory=dict)
    files: dict[str, bytes] = field(default_factory=dict)
    member_counts: dict[int, int] = field(default_factory=dict)
    sent_media: list[tuple[int, str, str, str | None]] = field(default_factory=list)
    _next_id: int = 1000

    def set_status(self, chat_id: int, user_id: int, status: str) -> None:
        self.statuses[(chat_id, user_id)] = status

    async def get_member(self, chat_id: int, user_id: int) -> MemberInfo:
        self.member_calls += 1
        if chat_id in self.unavailable:
            raise ChatUnavailable("Bad Request: member list is inaccessible")
        status = self.statuses.get((chat_id, user_id), "left")
        admin = status in ADMIN_STATUSES
        return MemberInfo(
            status=status,
            is_member=status in MEMBER_STATUSES,
            is_admin=admin,
            can_delete_messages=admin,
            can_restrict_members=admin,
            can_invite_users=admin,
        )

    async def delete_message(self, chat_id: int, message_id: int) -> bool:
        self.deleted.append((chat_id, message_id))
        return True

    async def send_message(self, chat_id: int, text: str, keyboard=None) -> int | None:
        if chat_id > 0 and chat_id in self.blocked_dm:
            return None
        self.sent.append((chat_id, text, keyboard))
        self._next_id += 1
        return self._next_id

    async def restrict(self, chat_id: int, user_id: int, until: int) -> bool:
        self.restricted.append((chat_id, user_id, until))
        return True

    async def create_invite(self, chat_id: int, name: str, expire: int | None,
                            member_limit: int | None = 1) -> str | None:
        return f"https://t.me/+invite{chat_id}"

    async def edit_message(self, chat_id: int, message_id: int, text: str, keyboard=None) -> bool:
        self.edited.append((chat_id, message_id, text, keyboard))
        return True

    async def unrestrict(self, chat_id: int, user_id: int) -> bool:
        self.unrestricted.append((chat_id, user_id))
        return True

    async def ban(self, chat_id: int, user_id: int, until: int = 0) -> bool:
        self.banned.append((chat_id, user_id, until))
        return True

    async def unban(self, chat_id: int, user_id: int) -> bool:
        self.unbanned.append((chat_id, user_id))
        return True

    async def send_ephemeral(self, chat_id: int, user_id: int, text: str, keyboard=None) -> bool:
        self.ephemeral.append((chat_id, user_id, text))
        return True

    async def leave_chat(self, chat_id: int) -> bool:
        self.left_chats.append(chat_id)
        return True

    async def migrated_to(self, chat_id: int) -> int | None:
        return None

    async def sticker_set_title(self, name: str) -> str | None:
        return self.sticker_titles.get(name)

    async def list_admins(self, chat_id: int) -> list[AdminInfo]:
        return [
            AdminInfo(user_id=u, name=f"user{u}", is_bot=u == self.bot_id, status=st)
            for (c, u), st in self.statuses.items() if c == chat_id and st in ADMIN_STATUSES
        ]

    async def download_file(self, file_id: str) -> bytes | None:
        return self.files.get(file_id)

    async def send_media(self, chat_id: int, kind: str, file_id: str,
                         caption: str | None = None) -> int | None:
        self.sent_media.append((chat_id, kind, file_id, caption))
        self._next_id += 1
        return self._next_id

    async def get_member_count(self, chat_id: int) -> int | None:
        return self.member_counts.get(chat_id)

    # помощники для проверок
    def sent_to(self, chat_id: int) -> list[tuple[int, str, object]]:
        return [s for s in self.sent if s[0] == chat_id]


@dataclass
class Env:
    app: AppContext
    gw: FakeGateway
    clock: FakeClock
    db_url: str
    _msg_id: int = 0

    def incoming(self, user_id: int = USER, group_id: int = GROUP, media_group_id: str | None = None,
                 text: str = "", sticker_set: str | None = None, **fields) -> Incoming:
        self._msg_id += 1
        return Incoming(
            group_id=group_id,
            group_title="Тестовая группа",
            user_id=user_id,
            user_name="Иван",
            message_id=self._msg_id,
            media_group_id=media_group_id,
            text=text,
            sticker_set=sticker_set,
            **fields,
        )

    async def send(self, user_id: int = USER, group_id: int = GROUP, **kw):
        return await self.app.guard.handle(self.incoming(user_id, group_id, **kw))


async def make_app(
    db_url: str, gw: FakeGateway, clock: FakeClock, sub_ttl: int = 30, neg_ttl: int = 3, owner_ids=(OWNER,)
) -> AppContext:
    engine = await create_engine(db_url)
    repo = Repository(make_sessionmaker(engine), clock=clock)
    perms = Permissions(gw, clock=clock, owner_ids=owner_ids)
    subs = SubscriptionService(repo, gw, positive_ttl=sub_ttl, negative_ttl=neg_ttl, clock=clock)
    flood = FloodTracker()
    captcha = CaptchaService(repo, gw, clock=clock)
    guard = GroupGuard(repo, gw, subs, perms, flood, captcha, clock=clock, mono=clock)
    app = AppContext(repo=repo, gw=gw, perms=perms, subs=subs, flood=flood, captcha=captcha, guard=guard,
                     dev_id=OWNER)
    app._engine = engine  # type: ignore[attr-defined]
    return app


@pytest.fixture
async def env(tmp_path):
    gw = FakeGateway()
    clock = FakeClock()
    db_url = f"sqlite+aiosqlite:///{tmp_path / 'test.db'}"
    app = await make_app(db_url, gw, clock)
    # Стандартная группа: бот — админ, ADMIN — админ, обязательный канал.
    gw.set_status(GROUP, BOT_ID, "administrator")
    gw.set_status(GROUP, ADMIN, "creator")
    gw.set_status(CHANNEL, BOT_ID, "administrator")
    await app.repo.register_group(GROUP, "Тестовая группа")
    await app.repo.add_resource(GROUP, CHANNEL, "channel", "Канал", "https://t.me/chan", ADMIN)
    yield Env(app=app, gw=gw, clock=clock, db_url=db_url)
    await app._engine.dispose()  # type: ignore[attr-defined]
