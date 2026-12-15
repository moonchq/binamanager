"""Доступ к данным. Настройки групп и списки ресурсов кэшируются в памяти
(процесс один), любые изменения через репозиторий сбрасывают кэш."""

from __future__ import annotations

import time
from typing import Callable

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker

from .models import (
    AdMark,
    Ban,
    BotGroup,
    BotTransaction,
    BotUser,
    Captcha,
    Group,
    KeyValue,
    KnownUser,
    LunaTx,
    MemberState,
    GroupMember,
    Mute,
    PersonalBot,
    Punishment,
    PunishmentHistory,
    PunishmentSetting,
    Resource,
    StaffRank,
    TrustedUser,
    Wallet,
    Warn,
)
from .services.moderation import WARN_DEFAULT

Clock = Callable[[], float]
LEARN_GROUPS = 2  # в стольких разных группах удалена — реклама везде
LEARN_CACHE = 300

SEEN_EVERY = 3600  # «писал в группе» записывается в БД не чаще раза в час на человека
GROUP_FIELDS = {
    "title",
    "invite_link",
    "perms",
    "sub_enabled",
    "flood_enabled",
    "flood_window",
    "captcha_threshold",
    "mute_threshold",
    "mute_minutes",
    "ads_enabled",
    "mat_enabled",
    "nsfw_enabled",
    "voice_text_enabled",
    "warn_limit",
    "warn_mute_minutes",
    "log_chat_id",
    "owner_bot_id",
    "added_by",
    "added_by_name",
}


class Repository:
    def __init__(self, sessionmaker: async_sessionmaker, clock: Clock = time.time) -> None:
        self._sm = sessionmaker
        self._clock = clock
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

    async def register_group(self, chat_id: int, title: str, owner_bot_id: int | None = None,
                             added_by: int | None = None,
                             added_by_name: str | None = None) -> Group:
        async with self._sm() as s, s.begin():
            group = await s.get(Group, chat_id)
            if group is None:
                group = Group(chat_id=chat_id, title=title, owner_bot_id=owner_bot_id,
                              added_by=added_by, added_by_name=(added_by_name or "")[:128] or None,
                              created_at=self.now())
                s.add(group)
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
            (StaffRank, StaffRank.group_id),
            (Warn, Warn.group_id),
            (Ban, Ban.group_id),
            (Mute, Mute.group_id),
            (AdMark, AdMark.group_id),
            (GroupMember, GroupMember.group_id),
            (BotGroup, BotGroup.group_id),
        )

    async def migrate_group(self, old_id: int, new_id: int) -> None:
        """Группа превратилась в супергруппу — переносим все данные на новый ID."""
        async with self._sm() as s, s.begin():
            for model, col in self._group_columns():
                await s.execute(update(model).where(col == old_id).values({col.key: new_id}))
        self._invalidate_all()

    async def delete_group(self, chat_id: int) -> None:
        """Удалить группу и все её данные: настройки, ресурсы, ранги, списки, историю."""
        async with self._sm() as s, s.begin():
            for model, col in self._group_columns():
                await s.execute(delete(model).where(col == chat_id))
        self._invalidate_all()

    # ---------- обязательные ресурсы ----------
    async def list_resources(self, group_id: int) -> list[Resource]:
        if group_id not in self._resources:
            async with self._sm() as s:
                rows = await s.scalars(
                    select(Resource).where(Resource.group_id == group_id).order_by(Resource.id)
                )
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
            res = Resource(
                group_id=group_id, chat_id=chat_id, kind=kind, title=title, url=url, added_by=added_by
            )
            s.add(res)
        self._invalidate_resources(group_id)
        return res

    async def delete_resource(self, group_id: int, resource_id: int) -> bool:
        async with self._sm() as s, s.begin():
            result = await s.execute(
                delete(Resource).where(Resource.group_id == group_id, Resource.id == resource_id)
            )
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

    async def count_trusted(self, group_id: int) -> int:
        async with self._sm() as s:
            return int(
                await s.scalar(select(func.count()).select_from(TrustedUser).where(TrustedUser.group_id == group_id))
                or 0
            )

    # ---------- пользователи, запустившие бота ----------
    async def mark_started(self, user_id: int) -> bool:
        """True — пользователь запустил бота впервые."""
        async with self._sm() as s, s.begin():
            if await s.get(BotUser, user_id) is not None:
                self._started.add(user_id)
                return False
            s.add(BotUser(user_id=user_id, started_at=self.now()))
        self._started.add(user_id)
        self._not_started.discard(user_id)
        return True

    # ---------- Luna ----------
    async def luna_balance(self, user_id: int) -> int:
        async with self._sm() as s:
            wallet = await s.get(Wallet, user_id)
            return int(wallet.balance) if wallet else 0

    async def luna_credit(self, user_id: int, amount: int, kind: str, reason: str = "",
                          external_id: str | None = None) -> bool:
        """Зачислить Luna. False — сумма некорректна или платёж уже учтён."""
        if amount <= 0:
            return False
        try:
            async with self._sm() as s, s.begin():
                if external_id:
                    found = await s.scalar(select(LunaTx.id).where(LunaTx.external_id == external_id))
                    if found is not None:
                        return False
                now = self.now()
                wallet = await s.get(Wallet, user_id)
                if wallet is None:
                    s.add(Wallet(user_id=user_id, balance=amount, updated_at=now))
                else:
                    wallet.balance += amount
                    wallet.updated_at = now
                s.add(LunaTx(user_id=user_id, amount=amount, kind=kind, reason=reason[:255],
                             external_id=external_id, created_at=now))
        except IntegrityError:
            # Параллельный запрос с тем же external_id успел первым.
            return False
        return True

    async def luna_debit(self, user_id: int, amount: int, kind: str, reason: str = "") -> bool:
        """Списать Luna, если хватает. False — не хватает или сумма некорректна."""
        if amount <= 0:
            return False
        async with self._sm() as s, s.begin():
            wallet = await s.get(Wallet, user_id)
            if wallet is None or wallet.balance < amount:
                return False
            now = self.now()
            wallet.balance -= amount
            wallet.updated_at = now
            s.add(LunaTx(user_id=user_id, amount=-amount, kind=kind, reason=reason[:255], created_at=now))
        return True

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
                wallet = await s.get(Wallet, user_id)
                if wallet is None or wallet.balance < amount:
                    return False, False
                now = self.now()
                wallet.balance -= amount
                wallet.updated_at = now
                s.add(LunaTx(user_id=user_id, amount=-amount, kind=kind, reason=reason[:255],
                             external_id=external_id, created_at=now))
        except IntegrityError:
            # Гонка: тот же external_id вставил параллельный запрос.
            return False, True
        return True, False

    async def luna_history(self, user_id: int, limit: int = 10) -> list[LunaTx]:
        async with self._sm() as s:
            rows = await s.scalars(
                select(LunaTx).where(LunaTx.user_id == user_id).order_by(LunaTx.id.desc()).limit(limit)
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
                update(Captcha)
                .where(Captcha.id == captcha_id, Captcha.status == "pending")
                .values(status=status)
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

    async def count_punishments(self, group_id: int, kind: str | None = None, since: int = 0) -> int:
        q = select(func.count()).select_from(Punishment).where(
            Punishment.group_id == group_id, Punishment.created_at >= since
        )
        if kind:
            q = q.where(Punishment.kind == kind)
        async with self._sm() as s:
            return int(await s.scalar(q) or 0)

    # ---------- статистика бота (админ-меню владельца) ----------
    async def bot_stats(self, since: int, active_since: int,
                        bot_id: int | None = None) -> dict[str, int]:
        """Цифры по группам: сколько групп, люди, активные, наказания.

        bot_id=None — все группы (панель основного Bina). Иначе — только
        группы этого персонального бота, чтобы мультибот не показывал
        статистику чужих групп."""
        async with self._sm() as s:
            if bot_id is None:
                out = {
                    "groups": int(await s.scalar(select(func.count()).select_from(Group)) or 0),
                    "users": int(await s.scalar(select(func.count()).select_from(BotUser)) or 0),
                    "active": int(await s.scalar(
                        select(func.count(func.distinct(GroupMember.user_id)))
                        .where(GroupMember.last_seen >= active_since)
                    ) or 0),
                    "warns": int(await s.scalar(
                        select(func.count()).select_from(Warn).where(Warn.created_at >= since)
                    ) or 0),
                }
                rows = await s.execute(
                    select(Punishment.kind, func.count())
                    .where(Punishment.created_at >= since)
                    .group_by(Punishment.kind)
                )
            else:
                groups = select(Group.chat_id).where(Group.owner_bot_id == bot_id)
                out = {
                    "groups": int(await s.scalar(
                        select(func.count()).select_from(Group).where(Group.owner_bot_id == bot_id)
                    ) or 0),
                    "users": int(await s.scalar(
                        select(func.count(func.distinct(GroupMember.user_id)))
                        .where(GroupMember.group_id.in_(groups))
                    ) or 0),
                    "active": int(await s.scalar(
                        select(func.count(func.distinct(GroupMember.user_id)))
                        .where(GroupMember.group_id.in_(groups),
                               GroupMember.last_seen >= active_since)
                    ) or 0),
                    "warns": int(await s.scalar(
                        select(func.count()).select_from(Warn)
                        .where(Warn.group_id.in_(groups), Warn.created_at >= since)
                    ) or 0),
                }
                rows = await s.execute(
                    select(Punishment.kind, func.count())
                    .where(Punishment.group_id.in_(groups), Punishment.created_at >= since)
                    .group_by(Punishment.kind)
                )
            for kind, n in rows.all():
                out[kind] = int(n)
        return out

    # ---------- кто писал в группе (для /all) ----------
    async def note_member(self, group_id: int, user_id: int, name: str) -> None:
        """Запомнить, что человек писал. В БД — не чаще раза в SEEN_EVERY на человека."""
        now = self.now()
        key = (group_id, user_id)
        if now - self._seen.get(key, -SEEN_EVERY) < SEEN_EVERY:
            return
        if len(self._seen) > 200_000:
            self._seen.clear()
        self._seen[key] = now
        async with self._sm() as s, s.begin():
            row = await s.get(GroupMember, key)
            if row is None:
                s.add(GroupMember(group_id=group_id, user_id=user_id, name=name[:128], last_seen=now))
            else:
                row.name, row.last_seen = name[:128], now

    async def forget_member(self, group_id: int, user_id: int) -> None:
        self._seen.pop((group_id, user_id), None)
        async with self._sm() as s, s.begin():
            await s.execute(delete(GroupMember).where(GroupMember.group_id == group_id,
                                                      GroupMember.user_id == user_id))

    async def recent_members(self, group_id: int, since: int, limit: int) -> list[tuple[int, str]]:
        """(id, имя) писавших с момента since, недавние первыми."""
        async with self._sm() as s:
            rows = await s.execute(
                select(GroupMember.user_id, GroupMember.name)
                .where(GroupMember.group_id == group_id, GroupMember.last_seen >= since)
                .order_by(GroupMember.last_seen.desc()).limit(limit)
            )
            return [(uid, name) for uid, name in rows.all()]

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
            row = await s.scalar(select(KnownUser.username).where(KnownUser.user_id == user_id)
                                 .order_by(KnownUser.updated_at.desc()).limit(1))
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

    async def set_rank(
        self, group_id: int, user_id: int, rank: int, assigned_by: int, name: str | None = None
    ) -> None:
        async with self._sm() as s, s.begin():
            row = await s.get(StaffRank, (group_id, user_id))
            if row is None:
                s.add(StaffRank(group_id=group_id, user_id=user_id, rank=rank, assigned_by=assigned_by,
                                name=(name or "")[:128] or None, updated_at=self.now()))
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
    async def add_warn(self, group_id: int, user_id: int, issued_by: int, reason: str,
                       name: str | None = None, seconds: int = WARN_DEFAULT) -> None:
        now = self.now()
        async with self._sm() as s, s.begin():
            s.add(Warn(group_id=group_id, user_id=user_id, issued_by=issued_by, reason=reason[:255],
                       name=(name or "")[:128] or None, created_at=now, until=now + seconds))

    @staticmethod
    def _warn_alive(now: int):
        """Действующее: не снято и не истекло (у старых записей без until — 30 дней)."""
        return and_(Warn.active.is_(True), or_(
            Warn.until > now, and_(Warn.until.is_(None), Warn.created_at >= now - WARN_DEFAULT)))

    async def active_warns(self, group_id: int, user_id: int, now: int) -> list[Warn]:
        async with self._sm() as s:
            rows = await s.scalars(
                select(Warn).where(Warn.group_id == group_id, Warn.user_id == user_id, self._warn_alive(now))
                .order_by(Warn.created_at)
            )
            return list(rows.all())

    async def remove_last_warn(self, group_id: int, user_id: int, now: int) -> bool:
        warns = await self.active_warns(group_id, user_id, now)
        if not warns:
            return False
        async with self._sm() as s, s.begin():
            await s.execute(update(Warn).where(Warn.id == warns[-1].id).values(active=False))
        return True

    async def clear_warns(self, group_id: int, user_id: int) -> None:
        async with self._sm() as s, s.begin():
            await s.execute(
                update(Warn).where(Warn.group_id == group_id, Warn.user_id == user_id).values(active=False)
            )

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
                    select(AdMark.target).group_by(AdMark.target)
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

    # ---------- банлист и мутлист ----------
    async def add_ban(self, group_id: int, user_id: int, name: str | None, until: int, reason: str = "",
                      banned_by: int | None = None, overwrite: bool = True) -> None:
        await self._add_sanction(Ban, group_id, user_id, name, until, reason, banned_by, overwrite)

    async def remove_ban(self, group_id: int, user_id: int) -> None:
        await self._remove_sanction(Ban, group_id, user_id)

    async def active_bans(self, group_id: int) -> list[Ban]:
        return await self._active_sanctions(Ban, group_id)

    async def add_mute(self, group_id: int, user_id: int, name: str | None, until: int, reason: str = "",
                       muted_by: int | None = None, overwrite: bool = True) -> None:
        await self._add_sanction(Mute, group_id, user_id, name, until, reason, muted_by, overwrite)

    async def remove_mute(self, group_id: int, user_id: int) -> None:
        await self._remove_sanction(Mute, group_id, user_id)

    async def active_mutes(self, group_id: int) -> list[Mute]:
        return await self._active_sanctions(Mute, group_id)

    async def _add_sanction(self, model, group_id: int, user_id: int, name: str | None, until: int,
                            reason: str, by: int | None, overwrite: bool) -> None:
        """overwrite=False — событие chat_member: не затирать причину и автора,
        если бот уже записал наказание сам."""
        async with self._sm() as s, s.begin():
            row = await s.get(model, (group_id, user_id))
            if row is None:
                s.add(model(group_id=group_id, user_id=user_id, name=(name or "")[:128] or None, until=until,
                            reason=reason[:255], banned_by=by, created_at=self.now()))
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
                select(model).where(model.group_id == group_id, or_(model.until == 0, model.until > now))
                .order_by(model.created_at.desc())
            )
            return list(rows)

    # ---------- предлист ----------
    async def warned_members(self, group_id: int, now: int) -> list[tuple[int, str | None, int, list[str]]]:
        """(user_id, имя, сколько действующих варнов, причины — новые первыми), больше варнов — выше."""
        async with self._sm() as s:
            rows = list(await s.scalars(
                select(Warn).where(Warn.group_id == group_id, self._warn_alive(now))
                .order_by(Warn.created_at.desc())
            ))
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

    async def list_punishment_settings(self, group_id: int) -> list[PunishmentSetting]:
        async with self._sm() as s:
            rows = await s.scalars(
                select(PunishmentSetting).where(PunishmentSetting.group_id == group_id)
            )
            return list(rows)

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
        q = select(func.count()).select_from(PunishmentHistory).where(
            PunishmentHistory.group_id == group_id,
            PunishmentHistory.user_id == user_id,
            PunishmentHistory.violation_kind == violation_kind,
            or_(
                PunishmentHistory.expires_at.is_(None),
                PunishmentHistory.expires_at > now,
            ),
        )
        async with self._sm() as s:
            return int(await s.scalar(q) or 0)

    async def get_latest_violation(
        self, group_id: int, user_id: int, violation_kind: str
    ) -> PunishmentHistory | None:
        async with self._sm() as s:
            return await s.scalar(
                select(PunishmentHistory).where(
                    PunishmentHistory.group_id == group_id,
                    PunishmentHistory.user_id == user_id,
                    PunishmentHistory.violation_kind == violation_kind,
                ).order_by(PunishmentHistory.created_at.desc())
            )

    async def clear_violations(self, group_id: int, user_id: int, violation_kind: str) -> None:
        now = self.now()
        async with self._sm() as s, s.begin():
            await s.execute(
                delete(PunishmentHistory).where(
                    PunishmentHistory.group_id == group_id,
                    PunishmentHistory.user_id == user_id,
                    PunishmentHistory.violation_kind == violation_kind,
                    or_(
                        PunishmentHistory.expires_at.is_(None),
                        PunishmentHistory.expires_at <= now,
                    ),
                )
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
    ) -> PersonalBot:
        now = self.now()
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
                created_at=now,
                updated_at=now,
            )
            s.add(bot)
        return bot

    async def get_personal_bot(self, bot_id: int) -> PersonalBot | None:
        async with self._sm() as s:
            return await s.get(PersonalBot, bot_id)

    async def get_personal_bot_by_token_hash(self, token_hash: str) -> PersonalBot | None:
        async with self._sm() as s:
            return await s.scalar(
                select(PersonalBot).where(PersonalBot.bot_token_hash == token_hash)
            )

    async def get_personal_bot_by_telegram_id(self, telegram_bot_id: int) -> PersonalBot | None:
        async with self._sm() as s:
            return await s.scalar(
                select(PersonalBot).where(PersonalBot.telegram_bot_id == telegram_bot_id)
            )

    async def list_personal_bots(self, owner_id: int) -> list[PersonalBot]:
        async with self._sm() as s:
            rows = await s.scalars(
                select(PersonalBot).where(PersonalBot.owner_id == owner_id)
            )
            return list(rows)

    async def list_active_personal_bots(self, owner_id: int) -> list[PersonalBot]:
        async with self._sm() as s:
            rows = await s.scalars(
                select(PersonalBot).where(
                    PersonalBot.owner_id == owner_id,
                    PersonalBot.is_active == True,
                )
            )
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
        allowed = {"bot_name", "bot_username", "encrypted_token", "description", "is_active", "updated_at"}
        unknown = set(fields) - allowed
        if unknown:
            raise ValueError(f"Неизвестные поля: {unknown}")
        now = self.now()
        if "updated_at" not in fields:
            fields["updated_at"] = now
        async with self._sm() as s, s.begin():
            await s.execute(update(PersonalBot).where(PersonalBot.id == bot_id).values(**fields))
        return await self.get_personal_bot(bot_id)

    async def delete_personal_bot(self, bot_id: int) -> bool:
        async with self._sm() as s, s.begin():
            result = await s.execute(delete(PersonalBot).where(PersonalBot.id == bot_id))
        return (result.rowcount or 0) > 0

    async def bot_has_groups(self, bot_id: int) -> bool:
        async with self._sm() as s:
            count = await s.scalar(
                select(func.count()).select_from(BotGroup).where(BotGroup.bot_id == bot_id)
            )
            return bool(count and count > 0)

    async def count_bot_groups(self, bot_id: int) -> int:
        async with self._sm() as s:
            return int(await s.scalar(
                select(func.count()).select_from(BotGroup).where(BotGroup.bot_id == bot_id)
            ) or 0)

    # ---------- группы персональных ботов ----------
    async def add_bot_group(
        self,
        bot_id: int,
        group_id: int,
        telegram_group_id: int,
        group_title: str,
        settings: str | None = None,
    ) -> BotGroup | None:
        """None — уже добавлен."""
        now = self.now()
        async with self._sm() as s, s.begin():
            exists = await s.scalar(
                select(BotGroup.id).where(BotGroup.bot_id == bot_id, BotGroup.group_id == group_id)
            )
            if exists:
                return None
            bg = BotGroup(
                bot_id=bot_id,
                group_id=group_id,
                telegram_group_id=telegram_group_id,
                group_title=group_title,
                settings=settings,
                added_at=now,
            )
            s.add(bg)
        return bg

    async def remove_bot_group(self, bot_id: int, group_id: int) -> bool:
        async with self._sm() as s, s.begin():
            result = await s.execute(
                delete(BotGroup).where(BotGroup.bot_id == bot_id, BotGroup.group_id == group_id)
            )
        return (result.rowcount or 0) > 0

    async def delete_bot_groups(self, bot_id: int) -> int:
        async with self._sm() as s, s.begin():
            result = await s.execute(delete(BotGroup).where(BotGroup.bot_id == bot_id))
        return int(result.rowcount or 0)

    async def get_bot_group(self, bot_id: int, group_id: int) -> BotGroup | None:
        async with self._sm() as s:
            return await s.scalar(
                select(BotGroup).where(
                    BotGroup.bot_id == bot_id,
                    BotGroup.group_id == group_id,
                )
            )

    async def list_bot_groups(self, bot_id: int) -> list[BotGroup]:
        async with self._sm() as s:
            rows = await s.scalars(
                select(BotGroup).where(BotGroup.bot_id == bot_id)
            )
            return list(rows)

    async def list_bot_groups_by_group(self, group_id: int) -> list[BotGroup]:
        async with self._sm() as s:
            rows = await s.scalars(
                select(BotGroup).where(BotGroup.group_id == group_id)
            )
            return list(rows)

    async def update_bot_group(self, bot_id: int, group_id: int, **fields) -> BotGroup | None:
        async with self._sm() as s, s.begin():
            await s.execute(
                update(BotGroup).where(
                    BotGroup.bot_id == bot_id,
                    BotGroup.group_id == group_id,
                ).values(**fields)
            )
        return await self.get_bot_group(bot_id, group_id)

    async def set_bot_group_error(self, bot_id: int, group_id: int, error: str | None) -> None:
        now = self.now()
        async with self._sm() as s, s.begin():
            await s.execute(
                update(BotGroup).where(
                    BotGroup.bot_id == bot_id,
                    BotGroup.group_id == group_id,
                ).values(last_error=error, updated_at=now)
            )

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

    async def get_bot_transaction(self, tx_id: int) -> BotTransaction | None:
        async with self._sm() as s:
            return await s.get(BotTransaction, tx_id)

    async def get_bot_transaction_by_external_id(self, external_id: str) -> BotTransaction | None:
        async with self._sm() as s:
            return await s.scalar(
                select(BotTransaction).where(BotTransaction.external_id == external_id)
            )

    async def count_bot_transactions_by_external_prefix(self, prefix: str) -> int:
        async with self._sm() as s:
            return int(
                await s.scalar(
                    select(func.count()).select_from(BotTransaction).where(
                        BotTransaction.external_id.like(prefix + "%")
                    )
                )
                or 0
            )

    async def list_bot_transactions(self, user_id: int, limit: int = 20) -> list[BotTransaction]:
        async with self._sm() as s:
            rows = await s.scalars(
                select(BotTransaction).where(
                    BotTransaction.user_id == user_id
                ).order_by(BotTransaction.id.desc()).limit(limit)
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
