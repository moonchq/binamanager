"""Доступ к данным. Настройки групп и списки ресурсов кэшируются в памяти
(процесс один), любые изменения через репозиторий сбрасывают кэш."""

from __future__ import annotations

import time
from collections.abc import Callable

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker

from .duel_store import DuelStore
from .models import (
    AdDeletion,
    AdMark,
    Ban,
    BotError,
    BotGroup,
    BotJoinEvent,
    BotTransaction,
    BotUser,
    Captcha,
    DuelChatStats,
    Group,
    GroupMember,
    KeyValue,
    KnownUser,
    LunaTx,
    Marriage,
    MemberState,
    MentionExclusion,
    MentionLog,
    MentionOptOut,
    MentionTemplate,
    Mute,
    PersonalBot,
    Punishment,
    PunishmentHistory,
    PunishmentSetting,
    Resource,
    StaffRank,
    StarOrder,
    TrustedUser,
    UserActivity,
    Wallet,
    Warn,
)
from .owner_store import OwnerStore
from .services.bot_plans import DAY, PLANS
from .services.moderation import WARN_DEFAULT

Clock = Callable[[], float]
LEARN_GROUPS = 2  # в стольких разных группах удалена — реклама везде
LEARN_CACHE = 300

SEEN_EVERY = 3600  # «писал в группе» записывается в БД не чаще раза в час на человека
MENTION_OPTOUT_TTL = 6 * 3600  # отказ от /all действует 6 часов
GROUP_FIELDS = {
    "rules_text",
    "marriage_price",
    "marriage_auto",
    "title",
    "invite_link",
    "perms",
    "sub_enabled",
    "flood_enabled",
    "flood_window",
    "captcha_threshold",
    "mute_threshold",
    "mute_minutes",
    "command_prefixes",
    "bare_commands",
    "ads_enabled",
    "ads_level",
    "ads_observe",
    "ads_allow",
    "mat_enabled",
    "nsfw_enabled",
    "voice_text_enabled",
    "warn_limit",
    "warn_mute_minutes",
    "log_chat_id",
    "owner_bot_id",
    "added_by",
    "added_by_name",
    "bot_added_by",
    "bot_added_by_name",
    "mention_enabled",
    "mention_cooldown",
    "mention_media_enabled",
    "mention_category",
    "mention_window_days",
    "mention_exclude_admins",
    "mention_exclude_bots",
    "mention_exclude_blacklist",
    "mention_respect_optout",
    "mention_max_people",
    "mention_interval",
    "mention_allowed_ids",
}


class InsufficientFunds(Exception):
    """На момент записи средств уже недостаточно."""


class Repository:
    def __init__(self, sessionmaker: async_sessionmaker, clock: Clock = time.time) -> None:
        self._sm = sessionmaker
        self._clock = clock
        self.duels = DuelStore(sessionmaker, lambda: self.now())
        self.owner = OwnerStore(sessionmaker, lambda: self.now())
        self._groups: dict[int, Group | None] = {}
        self._resources: dict[int, list[Resource]] = {}
        self._resource_index: dict[int, set[int]] | None = None  # resource chat -> groups
        self._trusted: dict[tuple[int, int], bool] = {}
        self._started: set[int] = set()
        self._not_started: set[int] = set()
        self._usernames: dict[str, int] = {}
        self._ranks: dict[tuple[int, int], int | None] = {}
        # Состояние антифлуда: читается на каждом сообщении, а меняется только
        # здесь же (set_flood_state) — после первого чтения запросов к БД нет.
        self._flood: dict[tuple[int, int], str] = {}
        self._sub_block_at: dict[tuple[int, int], int] = {}
        self._learned: tuple[int, frozenset[str]] | None = None  # (до какого времени, ссылки)
        self._seen: dict[tuple[int, int], int] = {}  # когда последний раз записали «писал в группе»
        self._activity: dict[tuple[int, int, int], int] = {}  # (user, group, day) -> сообщений
        self._last_seen_mem: dict[tuple[int, int], int] = {}

    def now(self) -> int:
        return int(self._clock())

    # ---------- группы ----------
    async def get_group(self, chat_id: int) -> Group | None:
        if chat_id in self._groups:
            return self._groups[chat_id]
        async with self._sm() as s:
            group = await s.get(Group, chat_id)
        self._groups[chat_id] = group
        return group

    async def register_group(
        self,
        chat_id: int,
        title: str,
        owner_bot_id: int | None = None,
        added_by: int | None = None,
        added_by_name: str | None = None,
    ) -> Group:
        async with self._sm() as s, s.begin():
            group = await s.get(Group, chat_id)
            if group is None:
                pending = await s.get(BotJoinEvent, chat_id)
                group = Group(
                    chat_id=chat_id,
                    title=title,
                    owner_bot_id=owner_bot_id,
                    added_by=added_by,
                    added_by_name=(added_by_name or "")[:128] or None,
                    bot_added_by=(pending.user_id if pending else None),
                    bot_added_by_name=((pending.user_name or "")[:128] or None) if pending else None,
                    created_at=self.now(),
                )
                s.add(group)
                if pending is not None:
                    await s.delete(pending)
            else:
                group.title = title
                if owner_bot_id is not None and group.owner_bot_id is None:
                    group.owner_bot_id = owner_bot_id
                if added_by is not None and group.added_by is None:
                    group.added_by = added_by
                    group.added_by_name = (added_by_name or "")[:128] or None
        self._groups.pop(chat_id, None)
        return await self.get_group(chat_id)  # type: ignore[return-value]

    async def update_group(self, chat_id: int, **fields) -> Group | None:
        unknown = set(fields) - GROUP_FIELDS
        if unknown:
            raise ValueError(f"Неизвестные поля: {unknown}")
        async with self._sm() as s, s.begin():
            await s.execute(update(Group).where(Group.chat_id == chat_id).values(**fields))
        self._groups.pop(chat_id, None)
        return await self.get_group(chat_id)

    async def replace_permissions(self, group: Group, value: str | None) -> bool:
        """Не затирать параллельную правку прав."""
        async with self._sm() as s, s.begin():
            updated = await s.scalar(
                update(Group)
                .where(
                    Group.chat_id == group.chat_id,
                    Group.created_at == group.created_at,
                    Group.perms.is_not_distinct_from(group.perms),
                )
                .values(perms=value)
                .returning(Group.chat_id)
            )
        self._groups.pop(group.chat_id, None)
        return updated is not None

    async def groups_with_rank(self, bot_id: int, main: bool, user_id: int):
        owned = Group.owner_bot_id == bot_id
        if main:
            owned = or_(owned, Group.owner_bot_id.is_(None))
        query = (
            select(Group, StaffRank.rank)
            .outerjoin(StaffRank, and_(StaffRank.group_id == Group.chat_id, StaffRank.user_id == user_id))
            .where(owned)
            .order_by(Group.title, Group.chat_id)
        )
        async with self._sm() as s:
            return (await s.execute(query)).all()

    async def list_groups(self) -> list[Group]:
        async with self._sm() as s:
            return list((await s.scalars(select(Group))).all())

    @staticmethod
    def _group_columns():
        """Все таблицы с данными группы и их колонка с ID группы."""
        return (
            (Group, Group.chat_id),
            (Resource, Resource.group_id),
            (TrustedUser, TrustedUser.group_id),
            (MemberState, MemberState.group_id),
            (Captcha, Captcha.group_id),
            (Punishment, Punishment.group_id),
            (AdDeletion, AdDeletion.group_id),
            (StaffRank, StaffRank.group_id),
            (Warn, Warn.group_id),
            (Ban, Ban.group_id),
            (Mute, Mute.group_id),
            (AdMark, AdMark.group_id),
            (GroupMember, GroupMember.group_id),
            (Marriage, Marriage.group_id),
            (DuelChatStats, DuelChatStats.group_id),
            (UserActivity, UserActivity.group_id),
            (BotJoinEvent, BotJoinEvent.chat_id),
            (MentionTemplate, MentionTemplate.group_id),
            (MentionOptOut, MentionOptOut.group_id),
            (MentionExclusion, MentionExclusion.group_id),
            (MentionLog, MentionLog.group_id),
            (PunishmentSetting, PunishmentSetting.group_id),
            (PunishmentHistory, PunishmentHistory.group_id),
        )

    async def migrate_group(self, old_id: int, new_id: int) -> None:
        """Группа превратилась в супергруппу — переносим все данные на новый ID."""
        async with self._sm() as s, s.begin():
            await self.duels.remove_group(s, old_id)
            for model, col in self._group_columns():
                await s.execute(update(model).where(col == old_id).values({col.key: new_id}))
            new_links = select(BotGroup.bot_id).where(BotGroup.group_id == new_id)
            await s.execute(delete(BotGroup).where(BotGroup.group_id == old_id, BotGroup.bot_id.in_(new_links)))
            await s.execute(
                update(BotGroup).where(BotGroup.group_id == old_id).values(group_id=new_id, telegram_group_id=new_id)
            )
        self._invalidate_all()

    async def delete_group(self, chat_id: int) -> None:
        """Удалить группу и все её данные: настройки, ресурсы, ранги, списки, историю."""
        async with self._sm() as s, s.begin():
            await self._delete_group_data(s, chat_id)
        self._invalidate_all()

    async def _delete_group_data(self, session, chat_id: int) -> None:
        await self.duels.remove_group(session, chat_id)
        for model, col in self._group_columns():
            await session.execute(delete(model).where(col == chat_id))

    # ---------- браки ----------
    @staticmethod
    def _active_marriages(group_id: int, now: int):
        return select(Marriage).where(
            Marriage.group_id == group_id, Marriage.ended_at.is_(None), Marriage.expires_at > now
        )

    @staticmethod
    async def _lock_marriages(session, group_id: int) -> Group | None:
        # PostgreSQL блокирует строку группы. В SQLite первой операцией берём блокировку записи.
        return await session.scalar(
            update(Group).where(Group.chat_id == group_id).values(marriage_price=Group.marriage_price).returning(Group)
        )

    async def marriage_of(self, group_id: int, user_id: int) -> Marriage | None:
        async with self._sm() as s:
            return await s.scalar(
                self._active_marriages(group_id, self.now()).where(
                    or_(Marriage.first_id == user_id, Marriage.second_id == user_id)
                )
            )

    async def marriage_list(self, group_id: int, page: int, *, top: bool = False) -> list[Marriage]:
        order = Marriage.started_at.asc() if top else Marriage.id.desc()
        async with self._sm() as s:
            query = self._active_marriages(group_id, self.now()).order_by(order, Marriage.id)
            return list(await s.scalars(query.offset((page - 1) * 10).limit(10)))

    async def marry(
        self, group_id: int, first: tuple[int, str], second: tuple[int, str], *, restore: bool = True
    ) -> bool:
        if first[0] == second[0]:
            return False
        (a, a_name), (b, b_name) = sorted((first, second))
        async with self._sm() as s, s.begin():
            if not await self._lock_marriages(s, group_id):
                return False
            now = self.now()
            if await s.scalar(
                self._active_marriages(group_id, now)
                .where(or_(Marriage.first_id.in_((a, b)), Marriage.second_id.in_((a, b))))
                .limit(1)
            ):
                return False
            previous = (
                await s.scalar(
                    select(Marriage)
                    .where(
                        Marriage.group_id == group_id,
                        Marriage.first_id == a,
                        Marriage.second_id == b,
                        Marriage.ended_at >= now - 3 * 86400,
                    )
                    .order_by(Marriage.ended_at.desc(), Marriage.id.desc())
                    .limit(1)
                )
                if restore
                else None
            )
            if previous is not None and previous.ended_at is not None:
                pause = now - previous.ended_at
                previous.started_at += pause
                previous.expires_at += pause
                previous.ended_at = None
                previous.first_name, previous.second_name = a_name[:128], b_name[:128]
            else:
                s.add(
                    Marriage(
                        group_id=group_id,
                        first_id=a,
                        second_id=b,
                        first_name=a_name[:128],
                        second_name=b_name[:128],
                        started_at=now,
                        expires_at=now + 30 * 86400,
                    )
                )
        return True

    async def end_marriage(self, group_id: int, marriage_id: int, *, left_at: int | None = None) -> bool:
        async with self._sm() as s, s.begin():
            group = await self._lock_marriages(s, group_id)
            if not group or (left_at is not None and not group.marriage_auto):
                return False
            now = self.now()
            query = update(Marriage).where(
                Marriage.group_id == group_id,
                Marriage.id == marriage_id,
                Marriage.ended_at.is_(None),
                Marriage.expires_at > now,
            )
            if left_at is not None:
                query = query.where(Marriage.started_at <= left_at)
            return await s.scalar(query.values(ended_at=now).returning(Marriage.id)) is not None

    async def reset_marriages(self, group_id: int) -> bool:
        async with self._sm() as s, s.begin():
            if not await self._lock_marriages(s, group_id):
                return False
            await s.execute(delete(Marriage).where(Marriage.group_id == group_id))
        return True

    async def detective_marriages(
        self, partner_id: int, requester_id: int, bot_id: int, main: bool
    ) -> list[tuple[Marriage, str]]:
        now = self.now()
        owned = Group.owner_bot_id == bot_id
        if main:
            owned = or_(owned, Group.owner_bot_id.is_(None))
        query = (
            select(Marriage, Group.title)
            .join(Group, Group.chat_id == Marriage.group_id)
            .where(
                owned,
                Marriage.ended_at.is_(None),
                Marriage.expires_at > now,
                or_(Marriage.first_id == partner_id, Marriage.second_id == partner_id),
                Marriage.first_id != requester_id,
                Marriage.second_id != requester_id,
            )
            .order_by(Marriage.started_at.desc(), Marriage.id.desc())
        )
        async with self._sm() as s:
            return [(row, title) for row, title in (await s.execute(query)).all()]

    async def finish_detective(self, charge_id: str, delivered: bool) -> None:
        async with self._sm() as s, s.begin():
            tx = await s.scalar(
                update(LunaTx)
                .where(LunaTx.external_id == charge_id, LunaTx.kind == "detective_hold")
                .values(kind="marriage_detective")
                .returning(LunaTx)
            )
            if tx is None or delivered:
                return
            await s.execute(
                update(Wallet)
                .where(Wallet.user_id == tx.user_id)
                .values(balance=Wallet.balance - tx.amount, updated_at=self.now())
            )
            s.add(
                LunaTx(
                    user_id=tx.user_id,
                    amount=-tx.amount,
                    kind="detective_refund",
                    reason="Отчёт не доставлен",
                    external_id=f"refund:{charge_id}",
                    created_at=self.now(),
                )
            )

    async def refund_expired_detectives(self) -> None:
        async with self._sm() as s:
            ids = list(
                await s.scalars(
                    select(LunaTx.external_id)
                    .where(LunaTx.kind == "detective_hold", LunaTx.created_at <= self.now() - 300)
                    .order_by(LunaTx.id)
                    .limit(100)
                )
            )
        for charge_id in ids:
            if charge_id:
                await self.finish_detective(charge_id, delivered=False)

    async def extend_marriage(self, group_id: int, user_id: int, marriage_id: int, half_days: int, nonce: str) -> str:
        if not 1 <= half_days <= 730:
            return "Проверьте срок."
        external_id = f"marriage:{nonce}"
        async with self._sm() as s, s.begin():
            if not await self._lock_marriages(s, group_id):
                return "Группа отключена."
            now = self.now()
            row = await s.scalar(
                self._active_marriages(group_id, now).where(
                    Marriage.id == marriage_id, or_(Marriage.first_id == user_id, Marriage.second_id == user_id)
                )
            )
            if row is None:
                return "Брак уже завершён."
            seconds = half_days * 43200
            if row.expires_at + seconds > now + 365 * 86400:
                return "Срок брака может быть не больше года."
            if await s.scalar(select(LunaTx.id).where(LunaTx.external_id == external_id)):
                return "Брак уже продлён."
            wallet = await s.scalar(
                update(Wallet)
                .where(Wallet.user_id == user_id, Wallet.balance >= half_days)
                .values(balance=Wallet.balance - half_days, updated_at=now)
                .returning(Wallet.user_id)
            )
            if wallet is None:
                return "Недостаточно Luna."
            s.add(
                LunaTx(
                    user_id=user_id,
                    amount=-half_days,
                    kind="marriage_extend",
                    reason="Продление брака",
                    external_id=external_id,
                    created_at=now,
                )
            )
            row.expires_at += seconds
        return f"К браку добавлено {half_days * 12} ч."

    # ---------- обязательные ресурсы ----------
    async def remember_bot_adder(self, chat_id: int, user_id: int, name: str) -> None:
        """Store Telegram's my_chat_member initiator, even before owner connects group."""
        async with self._sm() as s, s.begin():
            row = await s.get(BotJoinEvent, chat_id)
            if row is None:
                s.add(
                    BotJoinEvent(chat_id=chat_id, user_id=user_id, user_name=(name or "")[:128], created_at=self.now())
                )
            else:
                row.user_id, row.user_name, row.created_at = user_id, (name or "")[:128], self.now()

    async def list_resources(self, group_id: int) -> list[Resource]:
        if group_id not in self._resources:
            async with self._sm() as s:
                rows = await s.scalars(select(Resource).where(Resource.group_id == group_id).order_by(Resource.id))
                self._resources[group_id] = list(rows.all())
        return self._resources[group_id]

    async def add_resource(
        self, group_id: int, chat_id: int, kind: str, title: str, url: str, added_by: int
    ) -> Resource | None:
        """None — ресурс уже добавлен."""
        async with self._sm() as s, s.begin():
            exists = await s.scalar(
                select(Resource.id).where(Resource.group_id == group_id, Resource.chat_id == chat_id)
            )
            if exists:
                return None
            res = Resource(group_id=group_id, chat_id=chat_id, kind=kind, title=title, url=url, added_by=added_by)
            s.add(res)
        self._invalidate_resources(group_id)
        return res

    async def delete_resource(self, group_id: int, resource_id: int) -> bool:
        async with self._sm() as s, s.begin():
            result = await s.execute(delete(Resource).where(Resource.group_id == group_id, Resource.id == resource_id))
        self._invalidate_resources(group_id)
        return (result.rowcount or 0) > 0

    async def set_resource_error(self, resource_id: int, error: str | None) -> None:
        async with self._sm() as s, s.begin():
            res = await s.get(Resource, resource_id)
            if res is None or res.error == error:
                return
            res.error = error
            group_id = res.group_id
        self._invalidate_resources(group_id)

    async def groups_for_resource(self, resource_chat_id: int) -> set[int]:
        if self._resource_index is None:
            async with self._sm() as s:
                rows = (await s.execute(select(Resource.chat_id, Resource.group_id))).all()
            index: dict[int, set[int]] = {}
            for chat_id, group_id in rows:
                index.setdefault(chat_id, set()).add(group_id)
            self._resource_index = index
        return self._resource_index.get(resource_chat_id, set())

    # ---------- доверенные ----------
    async def is_trusted(self, group_id: int, user_id: int) -> bool:
        key = (group_id, user_id)
        if key not in self._trusted:
            if len(self._trusted) > 100_000:
                self._trusted.clear()  # кэш не должен расти бесконечно
            async with self._sm() as s:
                self._trusted[key] = (await s.get(TrustedUser, key)) is not None
        return self._trusted[key]

    async def add_trusted(self, group_id: int, user_id: int, added_by: int) -> bool:
        """False — уже был доверенным."""
        async with self._sm() as s, s.begin():
            if await s.get(TrustedUser, (group_id, user_id)) is not None:
                return False
            s.add(TrustedUser(group_id=group_id, user_id=user_id, added_by=added_by, created_at=self.now()))
        self._trusted[(group_id, user_id)] = True
        return True

    async def remove_trusted(self, group_id: int, user_id: int) -> bool:
        async with self._sm() as s, s.begin():
            result = await s.execute(
                delete(TrustedUser).where(TrustedUser.group_id == group_id, TrustedUser.user_id == user_id)
            )
        self._trusted[(group_id, user_id)] = False
        return (result.rowcount or 0) > 0

    async def trusted_ids(self, group_id: int) -> list[int]:
        async with self._sm() as s:
            return list(
                await s.scalars(
                    select(TrustedUser.user_id)
                    .where(TrustedUser.group_id == group_id)
                    .order_by(TrustedUser.user_id)
                    .limit(30)
                )
            )

    async def count_trusted(self, group_id: int) -> int:
        async with self._sm() as s:
            return int(
                await s.scalar(select(func.count()).select_from(TrustedUser).where(TrustedUser.group_id == group_id))
                or 0
            )

    # ---------- пользователи, запустившие бота ----------
    async def mark_started(self, user_id: int, first_name: str | None = None, username: str | None = None) -> bool:
        """True — пользователь запустил бота впервые."""
        async with self._sm() as s, s.begin():
            row = await s.get(BotUser, user_id)
            if row is not None:
                if first_name:
                    row.first_name = first_name[:128]
                if username is not None:
                    row.username = username.lstrip("@").lower()[:64] or None
                self._started.add(user_id)
                return False
            s.add(
                BotUser(
                    user_id=user_id,
                    started_at=self.now(),
                    first_name=(first_name or "")[:128] or None,
                    username=(username or "").lstrip("@").lower()[:64] or None,
                )
            )
        self._started.add(user_id)
        self._not_started.discard(user_id)
        return True

    async def user_started_at(self, user_id: int) -> int | None:
        """Дата первого /start; None — пользователь ещё не открывал бота."""
        async with self._sm() as s:
            row = await s.get(BotUser, user_id)
            return int(row.started_at) if row is not None else None

    async def list_bot_users(self, query: str | None = None, limit: int = 20, offset: int = 0) -> list[BotUser]:
        stmt = select(BotUser)
        q = (query or "").strip().lstrip("@").lower()
        if q:
            if q.isdigit():
                stmt = stmt.where(BotUser.user_id == int(q))
            else:
                stmt = stmt.where(
                    or_(
                        func.lower(BotUser.username).contains(q, autoescape=True),
                        func.lower(BotUser.first_name).contains(q, autoescape=True),
                    )
                )
        stmt = stmt.order_by(BotUser.started_at.desc(), BotUser.user_id).offset(max(0, offset))
        if limit > 0:
            stmt = stmt.limit(limit)
        async with self._sm() as s:
            return list((await s.scalars(stmt)).all())

    async def count_bot_users(self, query: str | None = None) -> int:
        stmt = select(func.count()).select_from(BotUser)
        q = (query or "").strip().lstrip("@").lower()
        if q:
            if q.isdigit():
                stmt = stmt.where(BotUser.user_id == int(q))
            else:
                stmt = stmt.where(
                    or_(
                        func.lower(BotUser.username).contains(q, autoescape=True),
                        func.lower(BotUser.first_name).contains(q, autoescape=True),
                    )
                )
        async with self._sm() as s:
            return int(await s.scalar(stmt) or 0)

    async def user_group_count(self, user_id: int) -> int:
        """Число групп, где пользователь известен из сообщений/chat_member."""
        async with self._sm() as s:
            return int(
                await s.scalar(select(func.count()).select_from(GroupMember).where(GroupMember.user_id == user_id)) or 0
            )

    async def user_punishment_history(self, user_id: int, limit: int = 10, offset: int = 0) -> list[PunishmentHistory]:
        async with self._sm() as s:
            rows = await s.scalars(
                select(PunishmentHistory)
                .where(PunishmentHistory.user_id == user_id)
                .order_by(PunishmentHistory.created_at.desc())
                .offset(max(0, offset))
                .limit(max(1, min(50, limit)))
            )
            return list(rows.all())

    # ---------- Luna ----------
    async def luna_balance(self, user_id: int) -> int:
        async with self._sm() as s:
            wallet = await s.get(Wallet, user_id)
            return int(wallet.balance) if wallet else 0

    async def save_star_order(self, order: StarOrder) -> None:
        async with self._sm() as s, s.begin():
            s.add(order)

    async def star_order(self, order_id: str) -> StarOrder | None:
        async with self._sm() as s:
            return await s.get(StarOrder, order_id)

    async def authorize_checkout(self, order_id: str, receiver: int, buyer: int, stars: int, query_id: str) -> bool:
        # Одна ссылка допускает один checkout. Повтор того же запроса безопасен.
        async with self._sm() as s, s.begin():
            reserved = await s.scalar(
                update(StarOrder)
                .where(
                    StarOrder.id == order_id,
                    StarOrder.receiver_bot_id == receiver,
                    StarOrder.user_id == buyer,
                    StarOrder.stars == stars,
                    StarOrder.product == "luna",
                    StarOrder.created_at >= self.now() - 86400,
                    or_(
                        StarOrder.status == "open",
                        and_(StarOrder.status == "checkout", StarOrder.checkout_id == query_id),
                    ),
                )
                .values(status="checkout", checkout_id=query_id)
                .returning(StarOrder.id)
            )
            return reserved is not None

    async def due_receipts(self) -> list[str]:
        async with self._sm() as s:
            return list(
                await s.scalars(
                    select(StarOrder.id)
                    .where(StarOrder.notify_at <= self.now())
                    .order_by(StarOrder.notify_at)
                    .limit(30)
                )
            )

    async def claim_receipt(self, order_id: str) -> StarOrder | None:
        async with self._sm() as s, s.begin():
            return await s.scalar(
                update(StarOrder)
                .where(StarOrder.id == order_id, StarOrder.status == "paid", StarOrder.notify_at <= self.now())
                .values(notify_at=self.now() + 120)
                .returning(StarOrder)
            )

    async def receipt_sent(self, order_id: str) -> None:
        async with self._sm() as s, s.begin():
            await s.execute(update(StarOrder).where(StarOrder.id == order_id).values(notify_at=None))

    async def hold_refund(self, order: StarOrder) -> None:
        async with self._sm() as s, s.begin():
            held = await s.scalar(
                update(StarOrder)
                .where(
                    StarOrder.id == order.id,
                    StarOrder.status == "paid",
                    StarOrder.charge_id == order.charge_id,
                )
                .values(status="refunding", notify_at=None)
                .returning(StarOrder)
            )
            if held is None:
                raise ValueError("Заказ уже обрабатывается")
            wallet = await s.scalar(
                update(Wallet)
                .where(Wallet.user_id == held.user_id, Wallet.balance >= held.amount)
                .values(balance=Wallet.balance - held.amount, updated_at=self.now())
                .returning(Wallet.user_id)
            )
            if wallet is None:
                raise ValueError("Недостаточно Luna для возврата")
            s.add(
                LunaTx(
                    user_id=held.user_id,
                    amount=-held.amount,
                    kind="refund_hold",
                    external_id=f"refund:{held.id}",
                    created_at=self.now(),
                )
            )

    async def finish_refund(self, order_id: str, success: bool) -> None:
        async with self._sm() as s, s.begin():
            order = await s.scalar(
                update(StarOrder)
                .where(StarOrder.id == order_id, StarOrder.status == "refunding")
                .values(status="refunded" if success else "paid")
                .returning(StarOrder)
            )
            if not order:
                return
            hold = await s.scalar(
                select(LunaTx).where(LunaTx.external_id == f"refund:{order_id}", LunaTx.kind == "refund_hold")
            )
            if not hold:
                raise ValueError("Нет резерва")
            if success:
                hold.kind = "stars_refund"
            else:
                await s.execute(
                    update(Wallet)
                    .where(Wallet.user_id == order.user_id)
                    .values(balance=Wallet.balance + order.amount, updated_at=self.now())
                )
                await s.delete(hold)

    async def purchase_by_id(self, tx_id: int) -> LunaTx | None:
        async with self._sm() as s:
            return await s.scalar(
                select(LunaTx).where(LunaTx.id == tx_id, LunaTx.kind == "purchase", LunaTx.amount > 0)
            )

    async def order_by_charge(self, charge: str) -> StarOrder | None:
        async with self._sm() as s:
            return await s.scalar(select(StarOrder).where(StarOrder.charge_id == charge))

    async def luna_credit(
        self,
        user_id: int,
        amount: int,
        kind: str,
        reason: str = "",
        external_id: str | None = None,
        *,
        order: StarOrder | None = None,
    ) -> bool:
        """Зачислить Luna. False — сумма некорректна или платёж уже учтён."""
        if amount <= 0:
            return False
        try:
            async with self._sm() as s, s.begin():
                now = self.now()
                if order is not None:
                    if not external_id or kind != "purchase" or order.user_id != user_id or order.amount != amount:
                        return False
                    if order.product == "legacy_luna":
                        order.status, order.charge_id, order.notify_at = "paid", external_id, now
                        s.add(order)
                    else:
                        changed = await s.scalar(
                            update(StarOrder)
                            .where(
                                StarOrder.id == order.id,
                                StarOrder.status == "checkout",
                                StarOrder.user_id == user_id,
                                StarOrder.stars == order.stars,
                                StarOrder.amount == amount,
                                StarOrder.product == "luna",
                                StarOrder.receiver_bot_id == order.receiver_bot_id,
                            )
                            .values(status="paid", charge_id=external_id, notify_at=now)
                            .returning(StarOrder.id)
                        )
                        if changed is None:
                            return False
                elif external_id:
                    found = await s.scalar(select(LunaTx.id).where(LunaTx.external_id == external_id))
                    if found is not None:
                        return False
                from sqlalchemy.dialects import postgresql, sqlite

                dialect = postgresql if s.get_bind().dialect.name == "postgresql" else sqlite
                stmt = dialect.insert(Wallet).values(user_id=user_id, balance=amount, updated_at=now)
                await s.execute(
                    stmt.on_conflict_do_update(
                        index_elements=[Wallet.user_id],
                        set_={"balance": Wallet.balance + amount, "updated_at": now},
                    )
                )
                s.add(
                    LunaTx(
                        user_id=user_id,
                        amount=amount,
                        kind=kind,
                        reason=reason[:255],
                        external_id=external_id,
                        created_at=now,
                    )
                )
        except IntegrityError:
            # Параллельный запрос с тем же external_id успел первым.
            return False
        return True

    async def luna_debit(self, user_id: int, amount: int, kind: str, reason: str = "") -> bool:
        """Списать Luna, если хватает. False — не хватает или сумма некорректна."""
        success, _ = await self.luna_debit_external(user_id, amount, kind, reason)
        return success

    async def luna_debit_external(
        self, user_id: int, amount: int, kind: str, reason: str = "", external_id: str | None = None
    ) -> tuple[bool, bool]:
        """Атомарное списание с защитой от повторного. (успех, повтор).

        В одной транзакции проверяем external_id и баланс, списываем и пишем LunaTx.
        Повтор (external_id уже есть) -> (False, True); не хватило -> (False, False)."""
        if amount <= 0:
            return False, False
        try:
            async with self._sm() as s, s.begin():
                if external_id:
                    found = await s.scalar(select(LunaTx.id).where(LunaTx.external_id == external_id))
                    if found is not None:
                        return False, True
                now = self.now()
                changed = await s.scalar(
                    update(Wallet)
                    .where(Wallet.user_id == user_id, Wallet.balance >= amount)
                    .values(balance=Wallet.balance - amount, updated_at=now)
                    .returning(Wallet.user_id)
                )
                if changed is None:
                    return False, False
                s.add(
                    LunaTx(
                        user_id=user_id,
                        amount=-amount,
                        kind=kind,
                        reason=reason[:255],
                        external_id=external_id,
                        created_at=now,
                    )
                )
        except IntegrityError:
            # Гонка: тот же external_id вставил параллельный запрос.
            return False, True
        return True, False

    async def luna_history(self, user_id: int, limit: int = 10, offset: int = 0) -> list[LunaTx]:
        async with self._sm() as s:
            rows = await s.scalars(
                select(LunaTx).where(LunaTx.user_id == user_id).order_by(LunaTx.id.desc()).offset(offset).limit(limit)
            )
            return list(rows)

    async def has_started(self, user_id: int) -> bool:
        if user_id in self._started:
            return True
        if user_id in self._not_started:
            return False  # /start идёт через mark_started и снимет отметку
        async with self._sm() as s:
            found = (await s.get(BotUser, user_id)) is not None
        if found:
            self._started.add(user_id)
        else:
            if len(self._not_started) > 200_000:
                self._not_started.clear()
            self._not_started.add(user_id)
        return found

    async def forget_started(self, user_id: int) -> None:
        """Пользователь заблокировал бота — больше ему не пишем."""
        self._started.discard(user_id)
        self._not_started.add(user_id)
        async with self._sm() as s, s.begin():
            await s.execute(delete(BotUser).where(BotUser.user_id == user_id))

    # ---------- состояние участника ----------
    async def get_flood_state(self, group_id: int, user_id: int) -> str:
        key = (group_id, user_id)
        state = self._flood.get(key)
        if state is None:
            async with self._sm() as s:
                st = await s.get(MemberState, key)
            state = st.flood_state if st else "normal"
            if len(self._flood) > 100_000:
                self._flood.clear()
            self._flood[key] = state
        return state

    async def set_flood_state(self, group_id: int, user_id: int, state: str) -> None:
        key = (group_id, user_id)
        if self._flood.get(key) == state:
            return  # уже так — не пишем
        await self._upsert_member(group_id, user_id, flood_state=state)
        self._flood[key] = state

    async def mark_sub_block(self, group_id: int, user_id: int) -> None:
        """Пишем не чаще раза в минуту: неподписанный, который шлёт сообщение за
        сообщением, не должен вызывать запись в БД на каждое."""
        key, now = (group_id, user_id), self.now()
        if now - self._sub_block_at.get(key, 0) < 60:
            return
        if len(self._sub_block_at) > 100_000:
            self._sub_block_at.clear()
        self._sub_block_at[key] = now
        await self._upsert_member(group_id, user_id, last_sub_block_at=now)

    async def blocked_groups_for_user(self, user_id: int, limit: int = 5) -> list[int]:
        async with self._sm() as s:
            rows = await s.scalars(
                select(MemberState.group_id)
                .where(MemberState.user_id == user_id, MemberState.last_sub_block_at.is_not(None))
                .order_by(MemberState.last_sub_block_at.desc())
                .limit(limit)
            )
            return list(rows.all())

    async def _upsert_member(self, group_id: int, user_id: int, **values) -> None:
        async with self._sm() as s, s.begin():
            st = await s.get(MemberState, (group_id, user_id))
            if st is None:
                st = MemberState(group_id=group_id, user_id=user_id, flood_state="normal")
                s.add(st)
            for k, v in values.items():
                setattr(st, k, v)
            st.updated_at = self.now()

    # ---------- CAPTCHA ----------
    async def create_captcha(self, captcha: Captcha) -> None:
        async with self._sm() as s, s.begin():
            # Старые незавершённые CAPTCHA этого пользователя в группе гасим:
            # действует только последняя.
            await s.execute(
                update(Captcha)
                .where(
                    Captcha.group_id == captcha.group_id,
                    Captcha.user_id == captcha.user_id,
                    Captcha.status == "pending",
                )
                .values(status="expired")
            )
            s.add(captcha)

    async def get_captcha(self, captcha_id: str) -> Captcha | None:
        async with self._sm() as s:
            return await s.get(Captcha, captcha_id)

    async def finish_captcha(self, captcha_id: str, status: str) -> bool:
        """Атомарно переводит CAPTCHA из pending в status. False — уже использована."""
        async with self._sm() as s, s.begin():
            result = await s.execute(
                update(Captcha).where(Captcha.id == captcha_id, Captcha.status == "pending").values(status=status)
            )
        return (result.rowcount or 0) == 1

    async def pending_captcha(self, group_id: int, user_id: int) -> Captcha | None:
        async with self._sm() as s:
            return await s.scalar(
                select(Captcha)
                .where(
                    Captcha.group_id == group_id,
                    Captcha.user_id == user_id,
                    Captcha.status == "pending",
                    Captcha.expires_at > self.now(),
                )
                .order_by(Captcha.created_at.desc())
                .limit(1)
            )

    async def count_captchas_since(self, group_id: int, user_id: int, since: int) -> int:
        async with self._sm() as s:
            return int(
                await s.scalar(
                    select(func.count())
                    .select_from(Captcha)
                    .where(Captcha.group_id == group_id, Captcha.user_id == user_id, Captcha.created_at >= since)
                )
                or 0
            )

    # ---------- наказания ----------
    async def add_punishment(
        self, group_id: int, user_id: int, kind: str, reason: str = "", duration: int | None = None
    ) -> None:
        async with self._sm() as s, s.begin():
            s.add(
                Punishment(
                    group_id=group_id,
                    user_id=user_id,
                    kind=kind,
                    reason=reason,
                    duration=duration,
                    created_at=self.now(),
                )
            )

    async def record_ad_deletion(self, group_id: int) -> None:
        async with self._sm() as s, s.begin():
            s.add(AdDeletion(group_id=group_id, created_at=self.now()))

    async def group_counts(self, gid: int, since: int) -> tuple[int, int, int, int]:
        """Сводка экрана группы за один запрос, включая старые отметки рекламы."""
        trusted = select(func.count()).select_from(TrustedUser).where(TrustedUser.group_id == gid)
        ads = (
            select(func.count())
            .select_from(AdDeletion)
            .where(AdDeletion.group_id == gid, AdDeletion.created_at >= since)
        )

        def events(kind: str):
            return func.count().filter(Punishment.kind == kind)

        query = select(
            trusted.scalar_subquery(), events("mute"), events("captcha"), events("ad") + ads.scalar_subquery()
        ).where(Punishment.group_id == gid, Punishment.created_at >= since)
        async with self._sm() as s:
            a, b, c, d = (await s.execute(query)).one()
            return a, b, c, d

    async def count_ad_deletions(self, group_id: int, since: int) -> int:
        legacy = await self.count_punishments(group_id, "ad", since)
        async with self._sm() as s:
            return legacy + int(
                await s.scalar(
                    select(func.count())
                    .select_from(AdDeletion)
                    .where(AdDeletion.group_id == group_id, AdDeletion.created_at >= since)
                )
                or 0
            )

    async def count_punishments(self, group_id: int, kind: str | None = None, since: int = 0) -> int:
        q = (
            select(func.count())
            .select_from(Punishment)
            .where(Punishment.group_id == group_id, Punishment.created_at >= since)
        )
        if kind:
            q = q.where(Punishment.kind == kind)
        async with self._sm() as s:
            return int(await s.scalar(q) or 0)

    # ---------- статистика бота (админ-меню владельца) ----------
    async def bot_stats(self, since: int, active_since: int, bot_id: int | None = None) -> dict[str, int]:
        """Цифры по группам: сколько групп, люди, активные, наказания.

        bot_id=None — все группы (панель основного Bina). Иначе — только
        группы этого персонального бота, чтобы мультибот не показывал
        статистику чужих групп."""
        async with self._sm() as s:
            if bot_id is None:
                out = {
                    "groups": int(await s.scalar(select(func.count()).select_from(Group)) or 0),
                    "users": int(await s.scalar(select(func.count()).select_from(BotUser)) or 0),
                    "bots": int(await s.scalar(select(func.count()).select_from(PersonalBot)) or 0),
                    "active": int(
                        await s.scalar(
                            select(func.count(func.distinct(GroupMember.user_id))).where(
                                GroupMember.last_seen >= active_since
                            )
                        )
                        or 0
                    ),
                    "warns": int(
                        await s.scalar(select(func.count()).select_from(Warn).where(Warn.created_at >= since)) or 0
                    ),
                    "punishments": int(await s.scalar(select(func.count()).select_from(Punishment)) or 0),
                    "purchases": int(
                        await s.scalar(select(func.count()).select_from(LunaTx).where(LunaTx.kind == "purchase")) or 0
                    ),
                    "luna_turnover": int(
                        await s.scalar(
                            select(func.coalesce(func.sum(LunaTx.amount), 0)).where(
                                LunaTx.kind == "purchase", LunaTx.amount > 0
                            )
                        )
                        or 0
                    ),
                }
                rows = await s.execute(
                    select(Punishment.kind, func.count())
                    .where(Punishment.created_at >= since)
                    .group_by(Punishment.kind)
                )
            else:
                groups = select(Group.chat_id).where(Group.owner_bot_id == bot_id)
                out = {
                    "groups": int(
                        await s.scalar(select(func.count()).select_from(Group).where(Group.owner_bot_id == bot_id)) or 0
                    ),
                    "bots": 1,
                    "users": int(
                        await s.scalar(
                            select(func.count(func.distinct(GroupMember.user_id))).where(
                                GroupMember.group_id.in_(groups)
                            )
                        )
                        or 0
                    ),
                    "active": int(
                        await s.scalar(
                            select(func.count(func.distinct(GroupMember.user_id))).where(
                                GroupMember.group_id.in_(groups), GroupMember.last_seen >= active_since
                            )
                        )
                        or 0
                    ),
                    "warns": int(
                        await s.scalar(
                            select(func.count())
                            .select_from(Warn)
                            .where(Warn.group_id.in_(groups), Warn.created_at >= since)
                        )
                        or 0
                    ),
                    "punishments": int(
                        await s.scalar(
                            select(func.count()).select_from(Punishment).where(Punishment.group_id.in_(groups))
                        )
                        or 0
                    ),
                    "purchases": 0,
                    "luna_turnover": 0,
                }
                rows = await s.execute(
                    select(Punishment.kind, func.count())
                    .where(Punishment.group_id.in_(groups), Punishment.created_at >= since)
                    .group_by(Punishment.kind)
                )
            for kind, n in rows.all():
                out[kind] = int(n)
            ads = select(func.count()).select_from(AdDeletion).where(AdDeletion.created_at >= since)
            if bot_id is not None:
                ads = ads.where(AdDeletion.group_id.in_(groups))
            out["ad"] = out.get("ad", 0) + int(await s.scalar(ads) or 0)
        return out

    # ---------- база участников (для /all) ----------
    async def note_member(
        self,
        group_id: int,
        user_id: int,
        name: str,
        username: str | None = None,
        is_bot: bool = False,
        *,
        wrote: bool = False,
        joined_at: int | None = None,
    ) -> None:
        """Запомнить участника (писал, вступил, повышён). В БД — не чаще раза
        в SEEN_EVERY на человека; username храним без @ в нижнем регистре."""
        now = self.now()
        key = (group_id, user_id)
        if wrote:
            self._last_seen_mem[key] = now
        if wrote and now - self._seen.get(key, -SEEN_EVERY) < SEEN_EVERY:
            return
        if len(self._seen) > 200_000:
            self._seen.clear()
        if wrote:
            self._seen[key] = now
        uname = (username or "").lstrip("@").lower()[:64] or None
        async with self._sm() as s, s.begin():
            row = await s.get(GroupMember, key)
            if row is None:
                s.add(
                    GroupMember(
                        group_id=group_id,
                        user_id=user_id,
                        name=name[:128],
                        username=uname,
                        is_bot=bool(is_bot),
                        first_seen=now,
                        last_seen=now,
                        joined_at=joined_at,
                        last_message_at=now if wrote else None,
                    )
                )
            else:
                row.name, row.last_seen = name[:128], now
                row.username, row.is_bot = uname, bool(is_bot)
                if wrote:
                    row.last_message_at = now
                if joined_at is not None:
                    row.joined_at = joined_at
                if not row.first_seen:
                    row.first_seen = now

    async def note_activity(self, group_id: int, user_id: int) -> None:
        """Учесть сообщение пользователя (в памяти; сбрасывается при чтении статистики)."""
        now = self.now()
        day = now // 86400
        key = (user_id, group_id, day)
        self._activity[key] = self._activity.get(key, 0) + 1
        self._last_seen_mem[(group_id, user_id)] = now

    async def _flush_activity(self) -> None:
        if not self._activity:
            return
        items = list(self._activity.items())
        self._activity.clear()
        async with self._sm() as s, s.begin():
            for (user_id, group_id, day), count in items:
                row = await s.get(UserActivity, (user_id, group_id, day))
                if row is None:
                    s.add(UserActivity(user_id=user_id, group_id=group_id, day=day, messages=count))
                else:
                    row.messages += count

    async def user_stats(self, user_id: int, group_id: int | None = None) -> dict[str, int | None]:
        """Актив пользователя: день, неделя, месяц, всё; первый и последний визит."""
        await self._flush_activity()
        now = self.now()
        today = now // 86400
        q = select(UserActivity.day, UserActivity.messages).where(UserActivity.user_id == user_id)
        if group_id is not None:
            q = q.where(UserActivity.group_id == group_id)
        async with self._sm() as s:
            rows = (await s.execute(q)).all()
            if group_id is None:
                first_seen = None
                last_seen = await s.scalar(
                    select(func.max(GroupMember.last_seen)).where(GroupMember.user_id == user_id)
                )
            else:
                first_seen = await s.scalar(
                    select(GroupMember.first_seen).where(
                        GroupMember.group_id == group_id, GroupMember.user_id == user_id
                    )
                )
                last_seen = await s.scalar(
                    select(GroupMember.last_seen).where(
                        GroupMember.group_id == group_id, GroupMember.user_id == user_id
                    )
                )
        day = week = month = total = 0
        for d, count in rows:
            d = int(d)
            count = int(count)
            total += count
            if d == today:
                day += count
            if d >= today - 6:
                week += count
            if d >= today - 29:
                month += count
        mem = (
            self._last_seen_mem.get((group_id, user_id), 0)
            if group_id is not None
            else max((v for (g, u), v in self._last_seen_mem.items() if u == user_id), default=0)
        )
        last = max(int(last_seen or 0), mem)
        return {
            "day": day,
            "week": week,
            "month": month,
            "all": total,
            "first_seen": int(first_seen) if first_seen else None,
            "last_active": last or None,
        }

    async def max_rank(self, user_id: int) -> int:
        async with self._sm() as s:
            value = await s.scalar(select(func.max(StaffRank.rank)).where(StaffRank.user_id == user_id))
        return int(value or 0)

    async def forget_member(self, group_id: int, user_id: int) -> None:
        self._seen.pop((group_id, user_id), None)
        self._last_seen_mem.pop((group_id, user_id), None)
        async with self._sm() as s, s.begin():
            await s.execute(delete(GroupMember).where(GroupMember.group_id == group_id, GroupMember.user_id == user_id))

    async def cleanup_candidates(
        self, group_id: int, mode: str, cutoff: int, limit: int, targets: tuple[int, ...] = ()
    ) -> list[tuple[int, str]]:
        member = GroupMember
        query = select(member).where(member.group_id == group_id, member.is_bot.is_(False))
        if targets:
            query = query.where(member.user_id.in_(targets))
        if mode == "new":
            query = query.where(member.joined_at >= cutoff).order_by(member.joined_at.desc())
        elif mode == "active":
            query = query.where(member.last_message_at >= cutoff - SEEN_EVERY).order_by(member.last_message_at.desc())
        else:
            query = query.where(
                member.last_message_at <= cutoff, or_(member.joined_at.is_(None), member.joined_at <= cutoff)
            ).order_by(member.last_message_at)
        async with self._sm() as s:
            rows = await s.scalars(query.order_by(member.user_id).limit(limit * 4))
            found = []
            for row in rows:
                memory_seen = self._last_seen_mem.get((group_id, row.user_id))
                seen = max(row.last_message_at or 0, memory_seen or 0)
                if mode == "inactive" and memory_seen is None:
                    # После перезапуска точное время последнего сообщения может быть на час позже записи.
                    seen += SEEN_EVERY
                if (mode == "active" and seen < cutoff) or (mode == "inactive" and seen > cutoff):
                    continue
                found.append((row.user_id, row.name))
            return found[:limit]

    async def recent_members(self, group_id: int, since: int, limit: int) -> list[tuple[int, str]]:
        """(id, имя) писавших с момента since, недавние первыми (совместимость)."""
        rows = await self.mention_members(group_id, since, limit)
        return [(uid, name) for uid, name, _, _, _ in rows]

    async def mention_members(
        self, group_id: int, since: int | None, limit: int = 0
    ) -> list[tuple[int, str, str | None, bool, int]]:
        """Участники из накопленной базы: (id, имя, username, is_bot, last_seen).
        since=None — все известные; иначе только активные с момента since."""
        q = select(
            GroupMember.user_id, GroupMember.name, GroupMember.username, GroupMember.is_bot, GroupMember.last_seen
        ).where(GroupMember.group_id == group_id)
        if since is not None:
            q = q.where(GroupMember.last_seen >= since)
        q = q.order_by(GroupMember.last_seen.desc())
        if limit and limit > 0:
            q = q.limit(limit)
        async with self._sm() as s:
            rows = await s.execute(q)
            return [(int(uid), name or "", uname, bool(bot), int(seen)) for uid, name, uname, bot, seen in rows.all()]

    async def count_group_members(self, group_id: int, since: int | None = None) -> int:
        q = select(func.count()).select_from(GroupMember).where(GroupMember.group_id == group_id)
        if since is not None:
            q = q.where(GroupMember.last_seen >= since)
        async with self._sm() as s:
            return int(await s.scalar(q) or 0)

    # ---------- отказ участника от призывов (временно, на 6 часов) ----------
    async def set_mention_optout(self, group_id: int, user_id: int, opted_out: bool) -> bool:
        """True — состояние изменилось. Отказ действует 6 часов с момента установки."""
        now = self.now()
        async with self._sm() as s, s.begin():
            row = await s.get(MentionOptOut, (group_id, user_id))
            if opted_out:
                if row is not None and now - int(row.created_at or 0) < MENTION_OPTOUT_TTL:
                    return False
                if row is None:
                    s.add(MentionOptOut(group_id=group_id, user_id=user_id, created_at=now))
                else:
                    row.created_at = now
                return True
            if row is None:
                return False
            active = now - int(row.created_at or 0) < MENTION_OPTOUT_TTL
            await s.execute(
                delete(MentionOptOut).where(MentionOptOut.group_id == group_id, MentionOptOut.user_id == user_id)
            )
            return active

    async def is_mention_opted_out(self, group_id: int, user_id: int) -> bool:
        now = self.now()
        async with self._sm() as s:
            row = await s.get(MentionOptOut, (group_id, user_id))
            return row is not None and now - int(row.created_at or 0) < MENTION_OPTOUT_TTL

    async def mention_optout_ids(self, group_id: int) -> set[int]:
        cutoff = self.now() - MENTION_OPTOUT_TTL
        async with self._sm() as s:
            rows = await s.scalars(
                select(MentionOptOut.user_id).where(
                    MentionOptOut.group_id == group_id, MentionOptOut.created_at > cutoff
                )
            )
            return set(rows.all())

    async def count_mention_optouts(self, group_id: int) -> int:
        cutoff = self.now() - MENTION_OPTOUT_TTL
        async with self._sm() as s:
            return int(
                await s.scalar(
                    select(func.count())
                    .select_from(MentionOptOut)
                    .where(MentionOptOut.group_id == group_id, MentionOptOut.created_at > cutoff)
                )
                or 0
            )

    # ---------- ручные исключения из призывов ----------
    async def add_mention_exclusion(self, group_id: int, user_id: int, name: str | None, added_by: int) -> bool:
        """False — уже был в исключениях."""
        async with self._sm() as s, s.begin():
            if await s.get(MentionExclusion, (group_id, user_id)) is not None:
                return False
            s.add(
                MentionExclusion(
                    group_id=group_id,
                    user_id=user_id,
                    name=(name or "")[:128] or None,
                    added_by=added_by,
                    created_at=self.now(),
                )
            )
        return True

    async def remove_mention_exclusion(self, group_id: int, user_id: int) -> bool:
        async with self._sm() as s, s.begin():
            result = await s.execute(
                delete(MentionExclusion).where(
                    MentionExclusion.group_id == group_id, MentionExclusion.user_id == user_id
                )
            )
        return (result.rowcount or 0) > 0

    async def list_mention_exclusions(self, group_id: int) -> list[MentionExclusion]:
        async with self._sm() as s:
            rows = await s.scalars(
                select(MentionExclusion)
                .where(MentionExclusion.group_id == group_id)
                .order_by(MentionExclusion.created_at.desc())
            )
            return list(rows.all())

    async def mention_exclusion_ids(self, group_id: int) -> set[int]:
        async with self._sm() as s:
            rows = await s.scalars(select(MentionExclusion.user_id).where(MentionExclusion.group_id == group_id))
            return set(rows.all())

    # ---------- шаблоны призыва ----------
    async def save_mention_template(
        self,
        group_id: int,
        name: str,
        title: str,
        body: str,
        *,
        emoji: str = "📢",
        style: str = "banner",
        mention_mode: str = "auto",
        layout: str = "inline",
        media_kind: str | None = None,
        media_file_id: str | None = None,
        created_by: int = 0,
    ) -> MentionTemplate:
        """Создать или заменить шаблон с тем же именем в группе."""
        key = name.strip().lower()[:64]
        now = self.now()
        async with self._sm() as s, s.begin():
            row = await s.scalar(
                select(MentionTemplate).where(MentionTemplate.group_id == group_id, MentionTemplate.name == key)
            )
            if row is None:
                row = MentionTemplate(group_id=group_id, name=key, created_by=created_by, created_at=now)
                s.add(row)
            row.title = title[:200]
            row.body = body[:4000]
            row.emoji = (emoji or "📢")[:32]
            row.style = style
            row.mention_mode = mention_mode
            row.layout = layout
            row.media_kind = media_kind
            row.media_file_id = media_file_id
            row.updated_at = now
            await s.flush()
            return row

    async def get_mention_template(self, group_id: int, name: str) -> MentionTemplate | None:
        key = name.strip().lstrip("@").lower()[:64]
        async with self._sm() as s:
            return await s.scalar(
                select(MentionTemplate).where(MentionTemplate.group_id == group_id, MentionTemplate.name == key)
            )

    async def get_mention_template_by_id(self, group_id: int, template_id: int) -> MentionTemplate | None:
        async with self._sm() as s:
            row = await s.get(MentionTemplate, template_id)
            return row if row is not None and row.group_id == group_id else None

    async def list_mention_templates(self, group_id: int) -> list[MentionTemplate]:
        async with self._sm() as s:
            rows = await s.scalars(
                select(MentionTemplate).where(MentionTemplate.group_id == group_id).order_by(MentionTemplate.name)
            )
            return list(rows.all())

    async def delete_mention_template(self, group_id: int, template_id: int) -> bool:
        async with self._sm() as s, s.begin():
            result = await s.execute(
                delete(MentionTemplate).where(MentionTemplate.group_id == group_id, MentionTemplate.id == template_id)
            )
        return (result.rowcount or 0) > 0

    # ---------- история призывов ----------
    async def add_mention_log(
        self,
        group_id: int,
        actor_id: int,
        actor_name: str,
        found_count: int,
        sent_count: int,
        message_count: int,
        error_count: int,
        *,
        template_name: str | None = None,
        media_kind: str | None = None,
        text_preview: str | None = None,
        coverage_known: int = 0,
        coverage_total: int | None = None,
    ) -> int:
        async with self._sm() as s, s.begin():
            row = MentionLog(
                group_id=group_id,
                actor_id=actor_id,
                actor_name=(actor_name or "")[:128],
                template_name=(template_name or "")[:64] or None,
                found_count=int(found_count),
                sent_count=int(sent_count),
                message_count=int(message_count),
                error_count=int(error_count),
                media_kind=media_kind,
                text_preview=(text_preview or "")[:255] or None,
                coverage_known=int(coverage_known),
                coverage_total=coverage_total,
                created_at=self.now(),
            )
            s.add(row)
            await s.flush()
            return int(row.id)

    async def list_mention_logs(self, group_id: int, limit: int = 10) -> list[MentionLog]:
        async with self._sm() as s:
            rows = await s.scalars(
                select(MentionLog).where(MentionLog.group_id == group_id).order_by(MentionLog.id.desc()).limit(limit)
            )
            return list(rows.all())

    # ---------- @username -> ID ----------
    async def remember_username(self, username: str | None, user_id: int) -> None:
        if not username:
            return
        key = username.lower()
        if self._usernames.get(key) == user_id:
            return  # запись в БД только при изменении
        if len(self._usernames) > 200_000:
            self._usernames.clear()
        async with self._sm() as s, s.begin():
            row = await s.get(KnownUser, key)
            if row is None:
                s.add(KnownUser(username=key, user_id=user_id, updated_at=self.now()))
            else:
                row.user_id, row.updated_at = user_id, self.now()
        self._usernames[key] = user_id

    async def username_of(self, user_id: int) -> str | None:
        """Последний известный @username пользователя (без @) или None."""
        async with self._sm() as s:
            row = await s.scalar(
                select(KnownUser.username)
                .where(KnownUser.user_id == user_id)
                .order_by(KnownUser.updated_at.desc())
                .limit(1)
            )
        return row

    async def user_by_username(self, username: str) -> int | None:
        key = username.lstrip("@").lower()
        if key in self._usernames:
            return self._usernames[key]
        async with self._sm() as s:
            row = await s.get(KnownUser, key)
        if row is not None:
            self._usernames[key] = row.user_id
        return row.user_id if row else None

    # ---------- ранги модерации ----------
    async def get_rank(self, group_id: int, user_id: int) -> int | None:
        """Назначенный ранг или None, если не назначали."""
        key = (group_id, user_id)
        if key not in self._ranks:
            if len(self._ranks) > 100_000:
                self._ranks.clear()
            async with self._sm() as s:
                row = await s.get(StaffRank, key)
            self._ranks[key] = row.rank if row else None
        return self._ranks[key]

    async def set_rank(self, group_id: int, user_id: int, rank: int, assigned_by: int, name: str | None = None) -> None:
        async with self._sm() as s, s.begin():
            row = await s.get(StaffRank, (group_id, user_id))
            if row is None:
                s.add(
                    StaffRank(
                        group_id=group_id,
                        user_id=user_id,
                        rank=rank,
                        assigned_by=assigned_by,
                        name=(name or "")[:128] or None,
                        updated_at=self.now(),
                    )
                )
            else:
                row.rank, row.assigned_by, row.updated_at = rank, assigned_by, self.now()
                if name:
                    row.name = name[:128]
        self._ranks[(group_id, user_id)] = rank

    async def list_ranks(self, group_id: int, include_removed: bool = False) -> list[StaffRank]:
        q = select(StaffRank).where(StaffRank.group_id == group_id)
        if not include_removed:
            q = q.where(StaffRank.rank > 0)
        async with self._sm() as s:
            rows = await s.scalars(q.order_by(StaffRank.rank.desc(), StaffRank.updated_at))
            return list(rows.all())

    # ---------- предупреждения ----------
    async def add_warn(
        self,
        group_id: int,
        user_id: int,
        issued_by: int,
        reason: str,
        name: str | None = None,
        seconds: int = WARN_DEFAULT,
    ) -> None:
        now = self.now()
        async with self._sm() as s, s.begin():
            s.add(
                Warn(
                    group_id=group_id,
                    user_id=user_id,
                    issued_by=issued_by,
                    reason=reason[:255],
                    name=(name or "")[:128] or None,
                    created_at=now,
                    until=now + seconds,
                )
            )

    @staticmethod
    def _warn_alive(now: int):
        """Действующее: не снято и не истекло (у старых записей без until — 30 дней)."""
        return and_(
            Warn.active.is_(True),
            or_(Warn.until > now, and_(Warn.until.is_(None), Warn.created_at >= now - WARN_DEFAULT)),
        )

    async def active_warns(self, group_id: int, user_id: int, now: int) -> list[Warn]:
        async with self._sm() as s:
            rows = await s.scalars(
                select(Warn)
                .where(Warn.group_id == group_id, Warn.user_id == user_id, self._warn_alive(now))
                .order_by(Warn.created_at, Warn.id)
            )
            return list(rows.all())

    async def remove_last_warn(self, group_id: int, user_id: int, now: int) -> bool:
        latest = (
            select(Warn.id)
            .where(Warn.group_id == group_id, Warn.user_id == user_id, self._warn_alive(now))
            .order_by(Warn.created_at.desc(), Warn.id.desc())
            .limit(1)
            .scalar_subquery()
        )
        async with self._sm() as s, s.begin():
            removed = await s.scalar(
                update(Warn)
                .where(Warn.id == latest, Warn.active.is_(True))
                .values(active=False)
                .returning(Warn.id)
                .execution_options(synchronize_session=False)
            )
            return removed is not None

    async def clear_warns(self, group_id: int, user_id: int) -> None:
        async with self._sm() as s, s.begin():
            await s.execute(update(Warn).where(Warn.group_id == group_id, Warn.user_id == user_id).values(active=False))

    # ---------- служебные значения ----------
    async def kv_get(self, key: str) -> str | None:
        async with self._sm() as s:
            row = await s.get(KeyValue, key)
        return row.value if row else None

    async def kv_set(self, key: str, value: str) -> None:
        async with self._sm() as s, s.begin():
            row = await s.get(KeyValue, key)
            if row is None:
                s.add(KeyValue(key=key, value=value))
            else:
                row.value = value

    # ---------- кэш ----------
    def _invalidate_resources(self, group_id: int) -> None:
        self._resources.pop(group_id, None)
        self._resource_index = None

    # ---------- обучение чистки рекламы ----------
    async def ad_target_kinds(self, group_id: int, names: set[str]) -> dict[str, str]:
        """Типы из локальных данных Telegram. Не запрашиваем страницы адресатов."""
        if not names:
            return {}
        kinds: dict[str, str] = {}
        async with self._sm() as s:
            rows = await s.execute(
                select(GroupMember.username, GroupMember.is_bot).where(
                    GroupMember.group_id == group_id, GroupMember.username.in_(names)
                )
            )
            for name, bot in rows:
                if not bot or name not in kinds:
                    kinds[name] = "bot" if bot else "user"
            known = await s.scalars(select(KnownUser.username).where(KnownUser.username.in_(names)))
            for name in known:
                kinds.setdefault(name, "user")
        return kinds

    async def add_ad_marks(self, group_id: int, bot_id: int, targets) -> None:
        targets = {t.lower()[:64] for t in targets}
        if not targets:
            return
        async with self._sm() as s, s.begin():
            for t in targets:
                await s.merge(AdMark(target=t, group_id=group_id, bot_id=bot_id, created_at=self.now()))
        self._learned = None

    async def forget_ad_marks(self, group_id: int, bot_id: int) -> None:
        """«Это не реклама»: ссылки этого бота в этой группе больше не считаются рекламой."""
        async with self._sm() as s, s.begin():
            await s.execute(delete(AdMark).where(AdMark.group_id == group_id, AdMark.bot_id == bot_id))
        self._learned = None

    async def learned_ad_targets(self) -> frozenset[str]:
        """Ссылки, удалённые как реклама хотя бы в двух разных группах."""
        if self._learned is None or self._learned[0] <= self.now():
            async with self._sm() as s:
                rows = await s.scalars(
                    select(AdMark.target)
                    .group_by(AdMark.target)
                    .having(func.count(func.distinct(AdMark.group_id)) >= LEARN_GROUPS)
                )
                self._learned = (self.now() + LEARN_CACHE, frozenset(rows.all()))
        return self._learned[1]

    def _invalidate_all(self) -> None:
        self._learned = None
        self._seen.clear()
        self._ranks.clear()
        self._groups.clear()
        self._resources.clear()
        self._resource_index = None
        self._trusted.clear()
        self._flood.clear()
        self._sub_block_at.clear()
        self._last_seen_mem.clear()

    # ---------- банлист и мутлист ----------
    async def add_ban(
        self,
        group_id: int,
        user_id: int,
        name: str | None,
        until: int,
        reason: str = "",
        banned_by: int | None = None,
        overwrite: bool = True,
    ) -> None:
        await self._add_sanction(Ban, group_id, user_id, name, until, reason, banned_by, overwrite)

    async def remove_ban(self, group_id: int, user_id: int) -> None:
        await self._remove_sanction(Ban, group_id, user_id)

    async def active_bans(self, group_id: int) -> list[Ban]:
        return await self._active_sanctions(Ban, group_id)

    async def add_mute(
        self,
        group_id: int,
        user_id: int,
        name: str | None,
        until: int,
        reason: str = "",
        muted_by: int | None = None,
        overwrite: bool = True,
    ) -> None:
        await self._add_sanction(Mute, group_id, user_id, name, until, reason, muted_by, overwrite)

    async def remove_mute(self, group_id: int, user_id: int) -> None:
        await self._remove_sanction(Mute, group_id, user_id)

    async def active_mutes(self, group_id: int) -> list[Mute]:
        return await self._active_sanctions(Mute, group_id)

    async def _add_sanction(
        self,
        model,
        group_id: int,
        user_id: int,
        name: str | None,
        until: int,
        reason: str,
        by: int | None,
        overwrite: bool,
    ) -> None:
        """overwrite=False — событие chat_member: не затирать причину и автора,
        если бот уже записал наказание сам."""
        async with self._sm() as s, s.begin():
            row = await s.get(model, (group_id, user_id))
            if row is None:
                s.add(
                    model(
                        group_id=group_id,
                        user_id=user_id,
                        name=(name or "")[:128] or None,
                        until=until,
                        reason=reason[:255],
                        banned_by=by,
                        created_at=self.now(),
                    )
                )
                return
            row.until = until
            if name:
                row.name = name[:128]
            if overwrite:
                row.reason, row.banned_by, row.created_at = reason[:255], by, self.now()

    async def _remove_sanction(self, model, group_id: int, user_id: int) -> None:
        async with self._sm() as s, s.begin():
            await s.execute(delete(model).where(model.group_id == group_id, model.user_id == user_id))

    async def _active_sanctions(self, model, group_id: int) -> list:
        now = self.now()
        async with self._sm() as s:
            rows = await s.scalars(
                select(model)
                .where(model.group_id == group_id, or_(model.until == 0, model.until > now))
                .order_by(model.created_at.desc())
            )
            return list(rows)

    # ---------- предлист ----------
    async def warned_members(self, group_id: int, now: int) -> list[tuple[int, str | None, int, list[str]]]:
        """(user_id, имя, сколько действующих варнов, причины — новые первыми), больше варнов — выше."""
        async with self._sm() as s:
            rows = list(
                await s.scalars(
                    select(Warn)
                    .where(Warn.group_id == group_id, self._warn_alive(now))
                    .order_by(Warn.created_at.desc(), Warn.id.desc())
                )
            )
        out: dict[int, list] = {}
        for w in rows:
            item = out.setdefault(w.user_id, [w.user_id, w.name, 0, []])
            item[2] += 1
            item[1] = item[1] or w.name
            if w.reason and w.reason not in item[3]:
                item[3].append(w.reason)
        return sorted((tuple(v) for v in out.values()), key=lambda v: -v[2])

    # ---------- настройки наказаний ----------
    async def get_punishment_setting(self, group_id: int, violation_kind: str) -> PunishmentSetting | None:
        async with self._sm() as s:
            return await s.scalar(
                select(PunishmentSetting).where(
                    PunishmentSetting.group_id == group_id,
                    PunishmentSetting.violation_kind == violation_kind,
                )
            )

    async def upsert_punishment_setting(
        self,
        group_id: int,
        violation_kind: str,
        action: str,
        mute_duration: int = 3600,
        ban_duration: int = 0,
        warn_limit: int = 1,
        reset_interval: int = 0,
        enabled: bool = True,
        levels: str | None = None,
    ) -> PunishmentSetting:
        now = self.now()
        async with self._sm() as s, s.begin():
            setting = await s.scalar(
                select(PunishmentSetting).where(
                    PunishmentSetting.group_id == group_id,
                    PunishmentSetting.violation_kind == violation_kind,
                )
            )
            if setting is None:
                setting = PunishmentSetting(
                    group_id=group_id,
                    violation_kind=violation_kind,
                    action=action,
                    mute_duration=mute_duration,
                    ban_duration=ban_duration,
                    warn_limit=warn_limit,
                    reset_interval=reset_interval,
                    levels=levels,
                    enabled=enabled,
                    created_at=now,
                    updated_at=now,
                )
                s.add(setting)
            else:
                setting.action = action
                setting.mute_duration = mute_duration
                setting.ban_duration = ban_duration
                setting.warn_limit = warn_limit
                setting.reset_interval = reset_interval
                setting.levels = levels
                setting.enabled = enabled
                setting.updated_at = now
        return setting

    # ---------- история нарушений ----------
    async def add_punishment_history(
        self,
        group_id: int,
        user_id: int,
        violation_kind: str,
        violation_number: int,
        reason: str = "",
        expires_at: int | None = None,
    ) -> None:
        now = self.now()
        async with self._sm() as s, s.begin():
            s.add(
                PunishmentHistory(
                    group_id=group_id,
                    user_id=user_id,
                    violation_kind=violation_kind,
                    violation_number=violation_number,
                    reason=reason[:255],
                    expires_at=expires_at,
                    created_at=now,
                )
            )

    async def count_violations(self, group_id: int, user_id: int, violation_kind: str, now: int) -> int:
        """Подсчитать количество нарушений с учётом срока действия."""
        q = (
            select(func.count())
            .select_from(PunishmentHistory)
            .where(
                PunishmentHistory.group_id == group_id,
                PunishmentHistory.user_id == user_id,
                PunishmentHistory.violation_kind == violation_kind,
                or_(
                    PunishmentHistory.expires_at.is_(None),
                    PunishmentHistory.expires_at > now,
                ),
            )
        )
        async with self._sm() as s:
            return int(await s.scalar(q) or 0)

    async def get_latest_violation(self, group_id: int, user_id: int, violation_kind: str) -> PunishmentHistory | None:
        async with self._sm() as s:
            return await s.scalar(
                select(PunishmentHistory)
                .where(
                    PunishmentHistory.group_id == group_id,
                    PunishmentHistory.user_id == user_id,
                    PunishmentHistory.violation_kind == violation_kind,
                )
                .order_by(PunishmentHistory.created_at.desc())
            )

    # ---------- персональные боты ----------
    async def create_personal_bot(
        self,
        owner_id: int,
        bot_token_hash: str,
        bot_name: str,
        bot_username: str,
        encrypted_token: str,
        telegram_bot_id: int,
        description: str | None = None,
        purchase_id: int | None = None,
        reason: str = "",
        plan_code: str | None = None,
    ) -> PersonalBot:
        now = self.now()
        plan = PLANS.get(plan_code) if plan_code is not None else None
        if plan_code is not None and (plan is None or purchase_id is None):
            raise ValueError("Недействительный тариф")
        async with self._sm() as s, s.begin():
            bot = PersonalBot(
                owner_id=owner_id,
                bot_token_hash=bot_token_hash,
                bot_name=bot_name,
                bot_username=bot_username,
                encrypted_token=encrypted_token,
                telegram_bot_id=telegram_bot_id,
                description=description,
                is_active=True,
                subscription_until=now + plan.days * DAY if plan and plan.days else None,
                created_at=now,
                updated_at=now,
            )
            s.add(bot)
            if purchase_id is not None:
                await s.flush()
                tx = await s.scalar(
                    select(BotTransaction)
                    .where(
                        BotTransaction.id == purchase_id,
                        BotTransaction.user_id == owner_id,
                        BotTransaction.kind == "bot_creation",
                        BotTransaction.status == "pending",
                        BotTransaction.amount < 0,
                        BotTransaction.external_id.is_not(None),
                    )
                    .with_for_update()
                )
                if not tx or (plan is not None and tx.amount != -plan.price):
                    raise ValueError("Недействительная операция")
                wallet = await s.scalar(
                    update(Wallet)
                    .where(Wallet.user_id == owner_id, Wallet.balance >= -tx.amount)
                    .values(balance=Wallet.balance + tx.amount, updated_at=now)
                    .returning(Wallet.user_id)
                )
                if wallet is None:
                    raise InsufficientFunds()
                s.add(
                    LunaTx(
                        user_id=owner_id,
                        amount=tx.amount,
                        kind=tx.kind,
                        reason=reason[:255],
                        external_id=tx.external_id,
                        created_at=now,
                    )
                )
                tx.bot_id, tx.status = bot.id, "completed"
        return bot

    async def renew_personal_bot(self, owner_id: int, bot_id: int, plan_code: str, nonce: str) -> PersonalBot | None:
        plan = PLANS.get(plan_code)
        if plan is None:
            return None
        external_id = f"botrenew:{bot_id}:{nonce}"
        async with self._sm() as s, s.begin():
            # Первая операция записи сериализует продления и в SQLite, и в PostgreSQL.
            row = await s.scalar(
                update(PersonalBot)
                .where(
                    PersonalBot.id == bot_id,
                    PersonalBot.owner_id == owner_id,
                    PersonalBot.subscription_until.is_not(None),
                )
                .values(updated_at=PersonalBot.updated_at)
                .returning(PersonalBot)
            )
            if row is None or row.subscription_until is None:
                return None
            if await s.scalar(select(BotTransaction.id).where(BotTransaction.external_id == external_id)):
                return None
            now = self.now()
            wallet = await s.scalar(
                update(Wallet)
                .where(Wallet.user_id == owner_id, Wallet.balance >= plan.price)
                .values(balance=Wallet.balance - plan.price, updated_at=now)
                .returning(Wallet.user_id)
            )
            if wallet is None:
                raise InsufficientFunds()
            row.subscription_until = max(row.subscription_until, now) + plan.days * DAY if plan.days else None
            row.subscription_reminder_days = None
            row.updated_at = now
            s.add(
                BotTransaction(
                    user_id=owner_id,
                    amount=-plan.price,
                    kind="bot_subscription",
                    bot_id=bot_id,
                    status="completed",
                    external_id=external_id,
                    created_at=now,
                )
            )
            s.add(
                LunaTx(
                    user_id=owner_id,
                    amount=-plan.price,
                    kind="bot_subscription",
                    reason=f"Подписка @{row.bot_username} · {plan.label}",
                    external_id=external_id,
                    created_at=now,
                )
            )
            return row

    async def due_subscription_reminders(self, now: int) -> list[tuple[int, int]]:
        expires = PersonalBot.subscription_until
        last = PersonalBot.subscription_reminder_days
        async with self._sm() as s:
            rows = await s.execute(
                select(PersonalBot.id, expires)
                .where(expires > now, expires <= now + 3 * DAY, or_(last.is_(None), expires - now <= (last - 1) * DAY))
                .order_by(expires, PersonalBot.id)
                .limit(100)
            )
            return [(bot_id, until) for bot_id, until in rows]

    async def claim_subscription_reminder(self, bot_id: int, until: int, days: int) -> PersonalBot | None:
        last = PersonalBot.subscription_reminder_days
        now = self.now()
        if not (days - 1) * DAY < until - now <= days * DAY:
            return None
        async with self._sm() as s, s.begin():
            return await s.scalar(
                update(PersonalBot)
                .where(
                    PersonalBot.id == bot_id, PersonalBot.subscription_until == until, or_(last.is_(None), last > days)
                )
                .values(subscription_reminder_days=days)
                .returning(PersonalBot)
            )

    async def retry_subscription_reminder(self, bot_id: int, until: int, days: int) -> None:
        async with self._sm() as s, s.begin():
            await s.execute(
                update(PersonalBot)
                .where(
                    PersonalBot.id == bot_id,
                    PersonalBot.subscription_until == until,
                    PersonalBot.subscription_reminder_days == days,
                )
                .values(subscription_reminder_days=days + 1)
            )

    async def get_personal_bot(self, bot_id: int) -> PersonalBot | None:
        async with self._sm() as s:
            return await s.get(PersonalBot, bot_id)

    async def get_personal_bot_by_token_hash(self, token_hash: str) -> PersonalBot | None:
        async with self._sm() as s:
            return await s.scalar(select(PersonalBot).where(PersonalBot.bot_token_hash == token_hash))

    async def get_personal_bot_by_telegram_id(self, telegram_bot_id: int) -> PersonalBot | None:
        async with self._sm() as s:
            return await s.scalar(select(PersonalBot).where(PersonalBot.telegram_bot_id == telegram_bot_id))

    async def list_personal_bots(self, owner_id: int) -> list[PersonalBot]:
        async with self._sm() as s:
            rows = await s.scalars(select(PersonalBot).where(PersonalBot.owner_id == owner_id))
            return list(rows)

    async def list_all_active_personal_bots(self) -> list[PersonalBot]:
        async with self._sm() as s:
            rows = await s.scalars(select(PersonalBot).where(PersonalBot.is_active == True))
            return list(rows)

    async def list_all_personal_bots(self) -> list[PersonalBot]:
        """Все персональные боты — для панели создателя основного Bina."""
        async with self._sm() as s:
            rows = await s.scalars(select(PersonalBot).order_by(PersonalBot.created_at))
            return list(rows)

    async def update_personal_bot(
        self,
        bot_id: int,
        **fields,
    ) -> PersonalBot | None:
        allowed = {
            "bot_name",
            "bot_username",
            "encrypted_token",
            "bot_token_hash",
            "telegram_bot_id",
            "description",
            "is_active",
            "updated_at",
            "runtime_status",
            "last_error",
            "last_started_at",
            "last_stopped_at",
            "restart_count",
        }
        unknown = set(fields) - allowed
        if unknown:
            raise ValueError(f"Неизвестные поля: {unknown}")
        now = self.now()
        if "updated_at" not in fields:
            fields["updated_at"] = now
        async with self._sm() as s, s.begin():
            await s.execute(update(PersonalBot).where(PersonalBot.id == bot_id).values(**fields))
        return await self.get_personal_bot(bot_id)

    async def delete_personal_bot(self, bot_id: int, owner_id: int) -> bool:
        async with self._sm() as s, s.begin():
            telegram_id = await s.scalar(
                delete(PersonalBot)
                .where(PersonalBot.id == bot_id, PersonalBot.owner_id == owner_id)
                .returning(PersonalBot.telegram_bot_id)
            )
            if telegram_id is None:
                return False
            await s.execute(delete(BotGroup).where(BotGroup.bot_id == bot_id))
            await s.execute(delete(BotError).where(BotError.bot_id == bot_id))
            chats = await s.scalars(select(Group.chat_id).where(Group.owner_bot_id == telegram_id).with_for_update())
            for chat_id in chats:
                await self._delete_group_data(s, chat_id)
        self._invalidate_all()
        return True

    async def set_bot_runtime(
        self,
        bot_id: int,
        status: str,
        *,
        error: str | None = None,
        started: bool = False,
        stopped: bool = False,
        increment_restart: bool = False,
        clear_error: bool = False,
    ) -> None:
        """Обновить состояние рантайма, не трогая токен и настройки владельца."""
        now = self.now()
        values: dict = {"runtime_status": status, "updated_at": now}
        if error is not None:
            values["last_error"] = error[:1000]
        if started:
            values["last_started_at"] = now
            values["last_error"] = None
        if clear_error:
            values["last_error"] = None
        if stopped:
            values["last_stopped_at"] = now
        async with self._sm() as s, s.begin():
            if increment_restart:
                await s.execute(
                    update(PersonalBot)
                    .where(PersonalBot.id == bot_id)
                    .values(restart_count=PersonalBot.restart_count + 1)
                )
            await s.execute(update(PersonalBot).where(PersonalBot.id == bot_id).values(**values))

    async def add_bot_error(self, bot_id: int, error: str) -> BotError:
        entry = BotError(bot_id=bot_id, error=(error or "")[:1000], created_at=self.now())
        async with self._sm() as s, s.begin():
            s.add(entry)
        return entry

    async def list_bot_errors(self, bot_id: int, limit: int = 10) -> list[BotError]:
        async with self._sm() as s:
            rows = await s.scalars(
                select(BotError).where(BotError.bot_id == bot_id).order_by(BotError.id.desc()).limit(limit)
            )
            return list(rows)

    async def count_bot_errors(self, bot_id: int) -> int:
        async with self._sm() as s:
            return int(await s.scalar(select(func.count()).select_from(BotError).where(BotError.bot_id == bot_id)) or 0)

    async def count_bot_groups(self, bot_id: int) -> int:
        async with self._sm() as s:
            return int(await s.scalar(select(func.count()).select_from(BotGroup).where(BotGroup.bot_id == bot_id)) or 0)

    # ---------- группы персональных ботов ----------
    async def add_bot_group(
        self,
        bot_id: int,
        group_id: int,
        telegram_group_id: int,
        group_title: str,
        settings: str | None = None,
    ) -> BotGroup | None:
        async with self._sm() as s, s.begin():
            insert = postgresql.insert if s.get_bind().dialect.name == "postgresql" else sqlite.insert
            stmt = insert(BotGroup).values(
                bot_id=bot_id,
                group_id=group_id,
                telegram_group_id=telegram_group_id,
                group_title=group_title[:255],
                settings=settings,
            )
            return await s.scalar(
                stmt.on_conflict_do_update(
                    index_elements=[BotGroup.bot_id, BotGroup.group_id],
                    set_={"group_title": stmt.excluded.group_title},
                ).returning(BotGroup)
            )

    async def remove_bot_group(self, bot_id: int, group_id: int) -> bool:
        async with self._sm() as s, s.begin():
            result = await s.execute(delete(BotGroup).where(BotGroup.bot_id == bot_id, BotGroup.group_id == group_id))
        return (result.rowcount or 0) > 0

    async def get_bot_group(self, bot_id: int, group_id: int) -> BotGroup | None:
        async with self._sm() as s:
            return await s.scalar(
                select(BotGroup).where(
                    BotGroup.bot_id == bot_id,
                    BotGroup.group_id == group_id,
                )
            )

    async def list_bot_groups(self, bot_id: int, offset: int = 0, limit: int | None = None) -> list[BotGroup]:
        async with self._sm() as s:
            rows = await s.scalars(
                select(BotGroup).where(BotGroup.bot_id == bot_id).order_by(BotGroup.id).offset(offset).limit(limit)
            )
            return list(rows)

    async def list_bot_groups_by_group(self, group_id: int) -> list[BotGroup]:
        async with self._sm() as s:
            rows = await s.scalars(select(BotGroup).where(BotGroup.group_id == group_id))
            return list(rows)

    # ---------- транзакции создания ботов ----------
    async def create_bot_transaction(
        self,
        user_id: int,
        amount: int,
        kind: str,
        external_id: str | None = None,
        bot_id: int | None = None,
        status: str = "pending",
        metadata: str | None = None,
    ) -> BotTransaction:
        now = self.now()
        async with self._sm() as s, s.begin():
            tx = BotTransaction(
                user_id=user_id,
                amount=amount,
                kind=kind,
                external_id=external_id,
                bot_id=bot_id,
                status=status,
                meta=metadata,
                created_at=now,
            )
            s.add(tx)
        return tx

    async def finish_failed_purchase(self, tx_id: int) -> None:
        # Сохраняем совместимость старой истории «refunded» при откате.
        async with self._sm() as s, s.begin():
            await s.execute(
                update(BotTransaction)
                .where(BotTransaction.id == tx_id, BotTransaction.status == "pending")
                .values(status="refunded")
            )

    async def get_bot_transaction(self, tx_id: int) -> BotTransaction | None:
        async with self._sm() as s:
            return await s.get(BotTransaction, tx_id)

    async def get_bot_transaction_by_external_id(self, external_id: str) -> BotTransaction | None:
        async with self._sm() as s:
            return await s.scalar(select(BotTransaction).where(BotTransaction.external_id == external_id))

    async def count_bot_transactions_by_external_prefix(self, prefix: str) -> int:
        async with self._sm() as s:
            return int(
                await s.scalar(
                    select(func.count())
                    .select_from(BotTransaction)
                    .where(BotTransaction.external_id.like(prefix + "%"))
                )
                or 0
            )

    async def list_bot_transactions(self, user_id: int, limit: int = 20) -> list[BotTransaction]:
        async with self._sm() as s:
            rows = await s.scalars(
                select(BotTransaction)
                .where(BotTransaction.user_id == user_id)
                .order_by(BotTransaction.id.desc())
                .limit(limit)
            )
            return list(rows)

    async def update_bot_transaction(self, tx_id: int, **fields) -> BotTransaction | None:
        allowed = {"status", "bot_id", "meta"}
        unknown = set(fields) - allowed
        if unknown:
            raise ValueError(f"Неизвестные поля: {unknown}")
        async with self._sm() as s, s.begin():
            await s.execute(update(BotTransaction).where(BotTransaction.id == tx_id).values(**fields))
        return await self.get_bot_transaction(tx_id)
