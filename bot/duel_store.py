"""Переходы дуэли и расчёт ставок в одной транзакции."""

from __future__ import annotations

import secrets
from collections.abc import Callable

from sqlalchemy import delete, or_, select, update
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .models import Duel, DuelChatStats, DuelStats, Group, LunaTx, Wallet

INVITE_SECONDS = 120
TURN_SECONDS = 60
MAX_STAKE = 100_000
LIVE = ("invite", "active")
_RANDOM = secrets.SystemRandom()


class DuelStore:
    def __init__(self, sessions: async_sessionmaker, now: Callable[[], int]) -> None:
        self.sessions = sessions
        self.now = now

    @staticmethod
    async def _lock_group(session: AsyncSession, gid: int) -> bool:
        # Блокируем группу раньше дуэли и кошельков, включая SQLite.
        return (
            await session.scalar(
                update(Group).where(Group.chat_id == gid).values(title=Group.title).returning(Group.chat_id)
            )
            is not None
        )

    @staticmethod
    async def _busy(session: AsyncSession, gid: int, users: tuple[int, int]) -> bool:
        return (
            await session.scalar(
                select(Duel.id)
                .where(
                    Duel.group_id == gid,
                    Duel.status.in_(LIVE),
                    or_(Duel.first_id.in_(users), Duel.second_id.in_(users)),
                )
                .limit(1)
            )
            is not None
        )

    async def create(
        self,
        gid: int,
        bot_id: int,
        first: tuple[int, str],
        second: tuple[int, str],
        stake: int,
        *,
        thread_id: int | None = None,
    ) -> Duel | None:
        if first[0] == second[0] or not 0 <= stake <= MAX_STAKE:
            return None
        async with self.sessions() as session, session.begin():
            if not await self._lock_group(session, gid) or await self._busy(session, gid, (first[0], second[0])):
                return None
            row = Duel(
                id=secrets.token_hex(12),
                group_id=gid,
                bot_id=bot_id,
                first_id=first[0],
                second_id=second[0],
                first_name=first[1][:128],
                second_name=second[1][:128],
                stake=stake,
                thread_id=thread_id,
                status="invite",
                deadline=self.now() + INVITE_SECONDS,
            )
            session.add(row)
        return row

    async def bind(self, duel_id: str, message_id: int) -> bool:
        async with self.sessions() as session, session.begin():
            return (
                await session.scalar(
                    update(Duel)
                    .where(Duel.id == duel_id, Duel.status == "invite", Duel.message_id.is_(None))
                    .values(message_id=message_id, deadline=self.now() + INVITE_SECONDS)
                    .returning(Duel.id)
                )
                is not None
            )

    async def discard_unpublished(self, duel_id: str) -> None:
        async with self.sessions() as session, session.begin():
            await session.execute(delete(Duel).where(Duel.id == duel_id, Duel.message_id.is_(None)))

    async def get(self, duel_id: str) -> Duel | None:
        async with self.sessions() as session:
            return await session.get(Duel, duel_id)

    async def stats(self, user_id: int, group_id: int | None = None) -> tuple[int, int]:
        async with self.sessions() as session:
            row = (
                await session.get(DuelChatStats, (group_id, user_id))
                if group_id is not None
                else await session.get(DuelStats, user_id)
            )
            return (row.wins, row.losses) if row else (0, 0)

    async def due(self) -> list[tuple[str, int, int]]:
        async with self.sessions() as session:
            rows = await session.execute(
                select(Duel.id, Duel.group_id, Duel.bot_id)
                .where(Duel.status.in_(LIVE), Duel.deadline <= self.now())
                .order_by(Duel.deadline)
                .limit(40)
            )
            return [(duel_id, gid, bid) for duel_id, gid, bid in rows]

    async def pending(self) -> list[tuple[str, int]]:
        async with self.sessions() as session:
            rows = await session.execute(
                select(Duel.id, Duel.bot_id)
                .where(Duel.render_after <= self.now())
                .order_by(Duel.render_after, Duel.id)
                .limit(40)
            )
            return [(duel_id, bid) for duel_id, bid in rows]

    async def render_result(self, duel_id: str, revision: int, retry: int | None = None) -> None:
        async with self.sessions() as session, session.begin():
            await session.execute(
                update(Duel)
                .where(Duel.id == duel_id, Duel.revision == revision)
                .values(render_after=self.now() + retry if retry else None)
            )

    async def replace_screen(self, duel_id: str, revision: int, message_id: int) -> bool:
        async with self.sessions() as session, session.begin():
            swapped = await session.scalar(
                update(Duel)
                .where(Duel.id == duel_id, Duel.revision == revision, Duel.new_screen.is_(True))
                .values(message_id=message_id, new_screen=False, render_after=None)
                .returning(Duel.id)
            )
            return swapped is not None

    async def move(
        self,
        duel_id: str,
        gid: int,
        bot_id: int,
        *,
        action: str,
        user_id: int | None = None,
        revision: int | None = None,
        message_id: int | None = None,
    ) -> str | None:
        """None означает, что состояние сменилось и нужно обновить сообщение."""
        async with self.sessions() as session, session.begin():
            if not await self._lock_group(session, gid):
                return "Дуэль недоступна"
            row = await session.get(Duel, duel_id)
            if not row or row.group_id != gid or row.bot_id != bot_id:
                return "Дуэль недоступна"
            now = self.now()
            if action != "timeout" and (row.revision != revision or row.message_id != message_id):
                return "Кнопка устарела"
            if action != "timeout" and not self._may_move(row, user_id):
                return "⏳ Не твой ход"
            if row.status in LIVE and row.deadline <= now:
                if row.status == "invite":
                    row.status, row.event = "closed", "expired"
                else:
                    await self._shoot(session, row, now, automatic=True)
            elif action == "timeout":
                return "Срок ещё не истёк"
            else:
                error = await self._click(session, row, action, user_id, now)
                if error:
                    return error
            row.revision += 1
            row.render_after = now if row.message_id else None
        return None

    @staticmethod
    def _may_move(row: Duel, uid: int | None) -> bool:
        if row.status == "invite":
            return uid == row.second_id
        if row.status == "active":
            return uid == row.player(row.turn)
        return uid in (row.first_id, row.second_id)

    async def _click(self, session: AsyncSession, row: Duel, action: str, uid: int | None, now: int) -> str | None:
        if row.status == "invite" and action in ("accept", "reject"):
            if action == "reject":
                row.status, row.event = "closed", "rejected"
                return None
            if row.stake and not await self._reserve(session, row, now):
                row.status, row.event = "closed", "low_balance"
                return None
            row.status, row.event, row.automatic = "active", "", False
            row.turn, row.chamber, row.spins = _RANDOM.randrange(2), 0, 0
            row.bullets = sum(1 << position for position in _RANDOM.sample(range(6), 2))
            row.deadline = now + TURN_SECONDS
            return None
        if row.status == "active" and action in ("spin", "shoot"):
            if action == "spin":
                mask = 1 << row.turn
                if row.spins & mask:
                    return "Прокрутка уже использована"
                row.spins |= mask
                row.chamber = (row.chamber + _RANDOM.randrange(6)) % 6
                row.event, row.automatic = "spin", False
            else:
                await self._shoot(session, row, now, automatic=False)
            return None
        if row.status == "finished" and action == "rematch":
            if await self._busy(session, row.group_id, (row.first_id, row.second_id)):
                return "Один из игроков уже в дуэли"
            if uid == row.second_id:
                row.first_id, row.second_id = row.second_id, row.first_id
                row.first_name, row.second_name = row.second_name, row.first_name
            row.status, row.event, row.automatic = "invite", "", False
            row.deadline = now + INVITE_SECONDS
            return None
        return "Дуэль завершена"

    @staticmethod
    def _ledger(row: Duel, user_id: int, amount: int, kind: str, now: int) -> LunaTx:
        return LunaTx(
            user_id=user_id,
            amount=amount,
            kind=kind,
            reason="Дуэль-рулетка",
            external_id=f"duel:{row.id}:{row.revision}:{kind}:{user_id}",
            created_at=now,
        )

    async def _reserve(self, session: AsyncSession, row: Duel, now: int) -> bool:
        wallets = list(
            await session.scalars(
                select(Wallet)
                .where(Wallet.user_id.in_((row.first_id, row.second_id)))
                .order_by(Wallet.user_id)
                .with_for_update()
            )
        )
        if len(wallets) != 2 or any(wallet.balance < row.stake for wallet in wallets):
            return False
        for wallet in wallets:
            wallet.balance -= row.stake
            wallet.updated_at = now
            session.add(self._ledger(row, wallet.user_id, -row.stake, "duel_stake", now))
        return True

    async def _shoot(self, session: AsyncSession, row: Duel, now: int, *, automatic: bool) -> None:
        row.automatic = automatic
        row.new_screen = True
        if not (row.bullets & (1 << row.chamber)):
            row.chamber = (row.chamber + 1) % 6
            row.turn = 1 - row.turn
            row.deadline = now + TURN_SECONDS
            row.event = "miss"
            return
        loser, winner = row.player(row.turn), row.player(1 - row.turn)
        if row.stake:
            prize = row.stake * 2
            await session.execute(
                update(Wallet).where(Wallet.user_id == winner).values(balance=Wallet.balance + prize, updated_at=now)
            )
            session.add(self._ledger(row, winner, prize, "duel_win", now))
        dialect = postgresql if session.get_bind().dialect.name == "postgresql" else sqlite
        for uid in sorted((winner, loser)):
            wins, losses = int(uid == winner), int(uid == loser)
            stmt = dialect.insert(DuelStats).values(user_id=uid, wins=wins, losses=losses)
            await session.execute(
                stmt.on_conflict_do_update(
                    index_elements=[DuelStats.user_id],
                    set_={"wins": DuelStats.wins + wins, "losses": DuelStats.losses + losses},
                )
            )
            chat_stmt = dialect.insert(DuelChatStats).values(
                group_id=row.group_id, user_id=uid, wins=wins, losses=losses
            )
            await session.execute(
                chat_stmt.on_conflict_do_update(
                    index_elements=[DuelChatStats.group_id, DuelChatStats.user_id],
                    set_={"wins": DuelChatStats.wins + wins, "losses": DuelChatStats.losses + losses},
                )
            )
        row.status, row.event, row.deadline = "finished", "hit", now + INVITE_SECONDS

    async def abandon(self, duel_id: str, gid: int, revision: int) -> None:
        async with self.sessions() as session, session.begin():
            if not await self._lock_group(session, gid):
                return
            row = await session.get(Duel, duel_id)
            if not row or row.group_id != gid or row.revision != revision:
                return
            if row.status == "active":
                await self._refund(session, [row])
            if row.status in LIVE:
                row.status = "closed"
                row.revision += 1
            row.render_after = None

    async def _refund(self, session: AsyncSession, rows: list[Duel]) -> None:
        refunds: dict[int, int] = {}
        now = self.now()
        for row in rows:
            if row.stake:
                for uid in (row.first_id, row.second_id):
                    refunds[uid] = refunds.get(uid, 0) + row.stake
                    session.add(self._ledger(row, uid, row.stake, "duel_refund", now))
        for uid, amount in sorted(refunds.items()):
            await session.execute(
                update(Wallet).where(Wallet.user_id == uid).values(balance=Wallet.balance + amount, updated_at=now)
            )

    async def remove_group(self, session: AsyncSession, gid: int) -> None:
        await self._lock_group(session, gid)
        rows = list(
            await session.scalars(select(Duel).where(Duel.group_id == gid, Duel.status == "active", Duel.stake > 0))
        )
        await self._refund(session, rows)
        await session.execute(delete(Duel).where(Duel.group_id == gid))
