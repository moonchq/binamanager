"""Данные панели владельца. Токены ботов и содержимое рассылок здесь не хранятся."""

from __future__ import annotations

import asyncio
import secrets
from collections.abc import Callable

from sqlalchemy import delete, func, literal, or_, select, update
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .models import (
    BotUser,
    Group,
    GroupMember,
    KnownUser,
    LunaTx,
    OwnerAccess,
    OwnerAudit,
    OwnerBroadcast,
    OwnerChat,
    OwnerDelivery,
    TimedLuna,
    Wallet,
)


def _insert(session: AsyncSession, model):
    return (postgresql if session.get_bind().dialect.name == "postgresql" else sqlite).insert(model)


class OwnerStore:
    def __init__(self, sessions: async_sessionmaker, now: Callable[[], int]) -> None:
        self.sessions, self.now = sessions, now
        self.locks = tuple(asyncio.Lock() for _ in range(64))

    def lock(self, gid: int) -> asyncio.Lock:
        return self.locks[gid % len(self.locks)]

    async def track_chat(self, bot_id: int, gid: int, title: str, present: bool) -> None:
        async with self.sessions() as s, s.begin():
            if present:
                stmt = _insert(s, OwnerChat).values(bot_id=bot_id, chat_id=gid, title=title[:255])
                await s.execute(
                    stmt.on_conflict_do_update(
                        index_elements=[OwnerChat.bot_id, OwnerChat.chat_id], set_={"title": stmt.excluded.title}
                    )
                )
            else:
                await s.execute(delete(OwnerChat).where(OwnerChat.bot_id == bot_id, OwnerChat.chat_id == gid))
                await s.execute(update(OwnerAccess).where(OwnerAccess.chat_id == gid).values(status="revoked"))

    async def chats(self, bot_id: int, query: str = "", page: int = 0, size: int = 10) -> list:
        old = select(Group.chat_id.label("gid"), Group.title.label("title")).where(
            or_(Group.owner_bot_id == bot_id, Group.owner_bot_id.is_(None)),
            ~select(OwnerChat.chat_id).where(OwnerChat.bot_id == bot_id, OwnerChat.chat_id == Group.chat_id).exists(),
        )
        tracked = select(OwnerChat.chat_id.label("gid"), OwnerChat.title.label("title")).where(
            OwnerChat.bot_id == bot_id
        )
        rows = tracked.union_all(old).subquery()
        q = select(rows)
        if query:
            if query.removeprefix("-").isascii() and query.removeprefix("-").isdecimal() and len(query) <= 19:
                q = q.where(rows.c.gid == int(query))
            else:
                q = q.where(func.lower(rows.c.title).contains(query.lower(), autoescape=True))
        async with self.sessions() as s:
            return list(
                (await s.execute(q.order_by(rows.c.title, rows.c.gid).offset(page * size).limit(size + 1))).all()
            )

    async def directory(self, query: str = "", page: int = 0, size: int = 10) -> list:
        users = select(
            BotUser.user_id.label("uid"),
            BotUser.first_name.label("name"),
            BotUser.username.label("username"),
            literal(0).label("priority"),
            BotUser.started_at.label("seen"),
        )
        members = select(
            GroupMember.user_id, GroupMember.name, GroupMember.username, literal(1), GroupMember.last_seen
        ).where(~GroupMember.is_bot)
        aliases = select(KnownUser.user_id, literal(None), KnownUser.username, literal(2), KnownUser.updated_at)
        wallets = select(Wallet.user_id, literal(None), literal(None), literal(3), Wallet.updated_at)
        combined = users.union_all(members, aliases, wallets).subquery()
        q = query.strip().lstrip("@").casefold()
        async with self.sessions() as s:
            matched = select(combined)
            if q:
                if q.isascii() and q.isdecimal():
                    if len(q) > 16:
                        return []
                    matched = matched.where(combined.c.uid == int(q))
                elif query.startswith("@"):
                    matched = matched.where(combined.c.username == q)
                else:
                    fold = func.owner_casefold if s.get_bind().dialect.name == "sqlite" else func.lower
                    matched = matched.where(
                        or_(
                            fold(combined.c.name).contains(q, autoescape=True),
                            fold(combined.c.username).contains(q, autoescape=True),
                        )
                    )
            candidates = matched.subquery()
            best = select(
                candidates,
                func.row_number()
                .over(
                    partition_by=candidates.c.uid,
                    order_by=(candidates.c.priority, candidates.c.seen.desc()),
                )
                .label("position"),
            ).subquery()
            rows = await s.execute(
                select(best.c.uid, best.c.name, best.c.username)
                .where(best.c.position == 1)
                .order_by(best.c.uid)
                .offset(page * size)
                .limit(size + 1)
            )
            return list(rows.all())

    async def access_token(self, token: str) -> OwnerAccess | None:
        async with self.sessions() as s:
            return await s.get(OwnerAccess, token)

    async def user_groups(self, uid: int, bot_id: int) -> list:
        async with self.sessions() as s:
            return list(
                (
                    await s.execute(
                        select(Group.chat_id, Group.title)
                        .join(GroupMember, GroupMember.group_id == Group.chat_id)
                        .where(
                            GroupMember.user_id == uid, or_(Group.owner_bot_id == bot_id, Group.owner_bot_id.is_(None))
                        )
                        .order_by(Group.title, Group.chat_id)
                        .limit(15)
                    )
                ).all()
            )

    async def access(self, gid: int) -> OwnerAccess | None:
        async with self.sessions() as s:
            return await s.scalar(select(OwnerAccess).where(OwnerAccess.chat_id == gid))

    async def request(self, gid: int, owner: int, creator: int) -> str | None:
        async with self.sessions() as s, s.begin():
            token = secrets.token_hex(12)
            stmt = _insert(s, OwnerAccess).values(
                token=token,
                chat_id=gid,
                owner_id=owner,
                creator_id=creator,
                status="pending",
                until=self.now() + 86400,
                admin_issued=False,
            )
            row = await s.scalar(
                stmt.on_conflict_do_update(
                    index_elements=[OwnerAccess.chat_id],
                    set_={
                        key: getattr(stmt.excluded, key)
                        for key in ("token", "owner_id", "creator_id", "status", "until")
                    },
                    where=~OwnerAccess.admin_issued
                    & ((OwnerAccess.until <= self.now()) | OwnerAccess.status.in_(("revoked", "rejected"))),
                ).returning(OwnerAccess.token)
            )
            return row

    async def change_access(self, gid: int, token: str, owner: int, creator: int, action: str) -> bool:
        valid = ("pending",) if action in ("active", "rejected") else ("active", "pending")
        async with self.sessions() as s, s.begin():
            changed = await s.scalar(
                update(OwnerAccess)
                .where(
                    OwnerAccess.token == token,
                    OwnerAccess.chat_id == gid,
                    OwnerAccess.owner_id == owner,
                    OwnerAccess.creator_id == creator,
                    OwnerAccess.status.in_(valid),
                    OwnerAccess.until > self.now(),
                )
                .values(status=action, until=self.now() + (86400 if action == "active" else 0))
                .returning(OwnerAccess.token)
            )
            if changed:
                s.add(
                    OwnerAudit(chat_id=gid, actor_id=creator, creator_id=creator, action=action, created_at=self.now())
                )
            return changed is not None

    async def creator_changed(self, gid: int, creator: int) -> None:
        async with self.sessions() as s, s.begin():
            await s.execute(
                update(OwnerAccess)
                .where(
                    OwnerAccess.chat_id == gid,
                    OwnerAccess.creator_id != creator,
                    OwnerAccess.status.in_(("active", "pending")),
                )
                .values(status="revoked", until=self.now())
            )

    async def mark_admin(self, gid: int, token: str, issued: bool) -> None:
        async with self.sessions() as s, s.begin():
            await s.execute(
                update(OwnerAccess)
                .where(OwnerAccess.chat_id == gid, OwnerAccess.token == token)
                .values(admin_issued=issued)
            )

    async def expired_admins(self) -> list[OwnerAccess]:
        async with self.sessions() as s:
            return list(
                await s.scalars(
                    select(OwnerAccess)
                    .where(
                        OwnerAccess.admin_issued.is_(True),
                        or_(OwnerAccess.status != "active", OwnerAccess.until <= self.now()),
                    )
                    .limit(20)
                )
            )

    async def audit(self, gid: int, actor: int, creator: int, action: str) -> None:
        async with self.sessions() as s, s.begin():
            s.add(
                OwnerAudit(chat_id=gid, actor_id=actor, creator_id=creator, action=action[:255], created_at=self.now())
            )

    async def audit_rows(self, gid: int, offset: int) -> list[OwnerAudit]:
        async with self.sessions() as s:
            return list(
                await s.scalars(
                    select(OwnerAudit)
                    .where(OwnerAudit.chat_id == gid)
                    .order_by(OwnerAudit.id.desc())
                    .offset(offset)
                    .limit(11)
                )
            )

    async def _change_wallet(self, s: AsyncSession, uid: int, amount: int, ref: str, reason: str) -> bool:
        now = self.now()
        if amount > 0:
            stmt = _insert(s, Wallet).values(user_id=uid, balance=amount, updated_at=now)
            await s.execute(
                stmt.on_conflict_do_update(
                    index_elements=[Wallet.user_id], set_={"balance": Wallet.balance + amount, "updated_at": now}
                )
            )
        elif not await s.scalar(
            update(Wallet)
            .where(Wallet.user_id == uid, Wallet.balance >= -amount)
            .values(balance=Wallet.balance + amount, updated_at=now)
            .returning(Wallet.user_id)
        ):
            return False
        s.add(
            LunaTx(user_id=uid, amount=amount, kind="owner_adjustment", reason=reason, external_id=ref, created_at=now)
        )
        return True

    async def luna(self, uid: int, amount: int, duration: int, ref: str) -> bool:
        if uid <= 0 or not 1 <= abs(amount) <= 1_000_000_000 or not 0 <= duration <= 366 * 86400:
            return False
        async with self.sessions() as s, s.begin():
            if not await self._change_wallet(s, uid, amount, f"owner:{ref}", "Операция владельца"):
                return False
            if duration:
                s.add(TimedLuna(id=ref, user_id=uid, amount=-amount, due_at=self.now() + duration, done=False))
            return True

    async def reverse_luna(self) -> None:
        async with self.sessions() as s:
            ids = list(
                await s.scalars(
                    select(TimedLuna.id)
                    .where(~TimedLuna.done, TimedLuna.due_at <= self.now())
                    .order_by(TimedLuna.due_at)
                    .limit(30)
                )
            )
        for key in ids:
            async with self.sessions() as s, s.begin():
                row = await s.scalar(
                    update(TimedLuna)
                    .where(TimedLuna.id == key, ~TimedLuna.done, TimedLuna.due_at <= self.now())
                    .values(due_at=self.now() + 3600)
                    .returning(TimedLuna)
                )
                if row and await self._change_wallet(
                    s, row.user_id, row.amount, f"owner-expire:{key}", "Истёк срок операции"
                ):
                    row.done = True

    async def add_broadcast(self, row: OwnerBroadcast) -> None:
        async with self.sessions() as s, s.begin():
            s.add(row)

    async def broadcasts(self, owner: int, bot: int, page: int = 0) -> list[OwnerBroadcast]:
        async with self.sessions() as s:
            return list(
                await s.scalars(
                    select(OwnerBroadcast)
                    .where(
                        OwnerBroadcast.owner_id == owner,
                        OwnerBroadcast.bot_id == bot,
                    )
                    .order_by(OwnerBroadcast.due_at.desc())
                    .offset(page * 10)
                    .limit(11)
                )
            )

    async def broadcast(self, bid: str, owner: int, bot: int) -> OwnerBroadcast | None:
        async with self.sessions() as s:
            return await s.scalar(
                select(OwnerBroadcast).where(
                    OwnerBroadcast.id == bid,
                    OwnerBroadcast.owner_id == owner,
                    OwnerBroadcast.bot_id == bot,
                )
            )

    async def broadcast_totals(self, bid: str, cycle: int) -> dict[str, int]:
        async with self.sessions() as s:
            return dict(
                (
                    await s.execute(
                        select(OwnerDelivery.status, func.count())
                        .where(
                            OwnerDelivery.broadcast_id == bid,
                            OwnerDelivery.cycle == cycle,
                        )
                        .group_by(OwnerDelivery.status)
                    )
                ).all()
            )

    async def cancel_broadcast(self, bid: str, owner: int, bot: int) -> bool:
        async with self.sessions() as s, s.begin():
            return bool(
                await s.scalar(
                    update(OwnerBroadcast)
                    .where(
                        OwnerBroadcast.id == bid,
                        OwnerBroadcast.owner_id == owner,
                        OwnerBroadcast.bot_id == bot,
                        OwnerBroadcast.status.in_(("scheduled", "running")),
                    )
                    .values(status="cancelled")
                    .returning(OwnerBroadcast.id)
                )
            )

    async def recover_deliveries(self, owner: int, bot: int) -> None:
        # После обрыва нельзя узнать, дошёл ли copyMessage. Никаких повторов таких отправок.
        async with self.sessions() as s, s.begin():
            selection = select(OwnerBroadcast.id).where(OwnerBroadcast.owner_id == owner, OwnerBroadcast.bot_id == bot)
            await s.execute(
                update(OwnerDelivery)
                .where(OwnerDelivery.status == "sending", OwnerDelivery.broadcast_id.in_(selection))
                .values(status="unknown")
            )

    async def next_broadcast(self, owner: int, bot: int) -> OwnerBroadcast | None:
        async with self.sessions() as s, s.begin():
            item = await s.scalar(
                select(OwnerBroadcast.id)
                .where(
                    OwnerBroadcast.owner_id == owner,
                    OwnerBroadcast.bot_id == bot,
                    OwnerBroadcast.status.in_(("running", "scheduled")),
                    OwnerBroadcast.due_at <= self.now(),
                )
                .order_by(OwnerBroadcast.due_at)
                .limit(1)
            )
            if not item:
                return None
            row = await s.scalar(
                update(OwnerBroadcast)
                .where(
                    OwnerBroadcast.id == item,
                    OwnerBroadcast.status == "scheduled",
                )
                .values(status="running", cycle=OwnerBroadcast.cycle + 1)
                .returning(OwnerBroadcast)
            )
            if row is None:
                current = await s.get(OwnerBroadcast, item)
                return current if current and current.status == "running" else None
            groups = (
                select(Group.chat_id)
                .where(or_(Group.owner_bot_id == bot, Group.owner_bot_id.is_(None)))
                .union(select(OwnerChat.chat_id).where(OwnerChat.bot_id == bot))
            )
            refs: set[int] = set(await s.scalars(groups)) if row.audience in ("groups", "all") else set()
            if row.audience in ("private", "all"):
                refs.update(await s.scalars(select(BotUser.user_id)))
            s.add_all(
                OwnerDelivery(broadcast_id=row.id, cycle=row.cycle, chat_id=gid, status="pending", message_ids=[])
                for gid in sorted(refs)
            )
            return row

    async def claim_delivery(self, row: OwnerBroadcast) -> OwnerDelivery | None:
        async with self.sessions() as s, s.begin():
            target = (
                select(OwnerDelivery.chat_id)
                .where(
                    OwnerDelivery.broadcast_id == row.id,
                    OwnerDelivery.cycle == row.cycle,
                    OwnerDelivery.status == "pending",
                )
                .order_by(OwnerDelivery.chat_id)
                .limit(1)
                .scalar_subquery()
            )
            return await s.scalar(
                update(OwnerDelivery)
                .where(
                    OwnerDelivery.broadcast_id == row.id,
                    OwnerDelivery.cycle == row.cycle,
                    OwnerDelivery.chat_id == target,
                    OwnerDelivery.status == "pending",
                    select(OwnerBroadcast.id)
                    .where(OwnerBroadcast.id == row.id, OwnerBroadcast.status == "running")
                    .exists(),
                )
                .values(status="sending")
                .returning(OwnerDelivery)
            )

    async def delivery_result(self, row: OwnerDelivery, status: str, ids: list[int], delete_seconds: int) -> None:
        async with self.sessions() as s, s.begin():
            await s.execute(
                update(OwnerDelivery)
                .where(
                    OwnerDelivery.broadcast_id == row.broadcast_id,
                    OwnerDelivery.cycle == row.cycle,
                    OwnerDelivery.chat_id == row.chat_id,
                    OwnerDelivery.status == "sending",
                )
                .values(
                    status=status,
                    message_ids=ids,
                    delete_at=self.now() + delete_seconds if delete_seconds and ids else None,
                )
            )

    async def complete_broadcast(self, row: OwnerBroadcast) -> dict[str, int] | None:
        async with self.sessions() as s, s.begin():
            totals = dict(
                (
                    await s.execute(
                        select(OwnerDelivery.status, func.count())
                        .where(
                            OwnerDelivery.broadcast_id == row.id,
                            OwnerDelivery.cycle == row.cycle,
                        )
                        .group_by(OwnerDelivery.status)
                    )
                ).all()
            )
            if totals.get("pending") or totals.get("sending"):
                return None
            due = row.due_at
            if row.repeat_seconds:
                due += (max(0, self.now() - due) // row.repeat_seconds + 1) * row.repeat_seconds
            if not await s.scalar(
                update(OwnerBroadcast)
                .where(
                    OwnerBroadcast.id == row.id,
                    OwnerBroadcast.status == "running",
                    OwnerBroadcast.cycle == row.cycle,
                )
                .values(status="scheduled" if row.repeat_seconds else "done", due_at=due)
                .returning(OwnerBroadcast.id)
            ):
                return None
            return totals

    async def due_deletions(self, owner: int, bot: int) -> list[OwnerDelivery]:
        async with self.sessions() as s:
            return list(
                await s.scalars(
                    select(OwnerDelivery)
                    .join(OwnerBroadcast, OwnerBroadcast.id == OwnerDelivery.broadcast_id)
                    .where(
                        OwnerDelivery.delete_at <= self.now(),
                        OwnerBroadcast.owner_id == owner,
                        OwnerBroadcast.bot_id == bot,
                    )
                    .order_by(OwnerDelivery.delete_at)
                    .limit(20)
                )
            )

    async def finish_delete(self, row: OwnerDelivery, retry: int | None = None) -> None:
        async with self.sessions() as s, s.begin():
            await s.execute(
                update(OwnerDelivery)
                .where(
                    OwnerDelivery.broadcast_id == row.broadcast_id,
                    OwnerDelivery.cycle == row.cycle,
                    OwnerDelivery.chat_id == row.chat_id,
                )
                .values(delete_at=self.now() + retry if retry else None)
            )
