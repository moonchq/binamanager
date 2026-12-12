"""Таблицы SQLite (SQLAlchemy 2.x, декларативный стиль)."""

from __future__ import annotations

from sqlalchemy import BigInteger, Boolean, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Group(Base):
    """Управляемая группа и её настройки."""

    __tablename__ = "groups"

    chat_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    title: Mapped[str] = mapped_column(String(255), default="")
    sub_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    flood_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    # Скользящее окно антифлуда, секунды.
    flood_window: Mapped[int] = mapped_column(Integer, default=10)
    # Сообщений за окно, после которых пользователь становится «подозрительным».
    captcha_threshold: Mapped[int] = mapped_column(Integer, default=8)
    # Сообщений за окно (включая уже отправленные), после которых выдаётся мут.
    mute_threshold: Mapped[int] = mapped_column(Integer, default=14)
    mute_minutes: Mapped[int] = mapped_column(Integer, default=30)
    # Удалять рекламу из сообщений других ботов.
    ads_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    # Антимат и анти-18+ (текст, подписи, пересылки, наборы стикеров). По умолчанию выключены.
    mat_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    nsfw_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    # Расшифровка голосовых и кружков текстом (нужен STT_API_KEY).
    voice_text_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    # Предупреждения: сколько до наказания и какое наказание (минуты мута, 0 — бан).
    warn_limit: Mapped[int] = mapped_column(Integer, default=3, server_default="3")
    warn_mute_minutes: Mapped[int] = mapped_column(Integer, default=1440, server_default="1440")
    # Журнал действий: чат или канал, куда бот пишет о модерации.
    log_chat_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    # Постоянная ссылка-приглашение, которую бот создал для команды «ссылка».
    invite_link: Mapped[str | None] = mapped_column(String(128), nullable=True)
    # Свои права группы («доступ бан 5»): JSON {ключ: ранг}. Пусто — по умолчанию (REQUIRED).
    perms: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[int] = mapped_column(BigInteger, default=0)


class Resource(Base):
    """Обязательный канал или группа для конкретной управляемой группы."""

    __tablename__ = "resources"
    __table_args__ = (UniqueConstraint("group_id", "chat_id", name="uq_resource"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    group_id: Mapped[int] = mapped_column(BigInteger, index=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, index=True)
    kind: Mapped[str] = mapped_column(String(16))  # channel | group
    title: Mapped[str] = mapped_column(String(255), default="")
    url: Mapped[str] = mapped_column(String(255))
    added_by: Mapped[int] = mapped_column(BigInteger)
    # Последняя ошибка доступа к ресурсу (бот потерял права и т.п.).
    error: Mapped[str | None] = mapped_column(Text, nullable=True)


class TrustedUser(Base):
    __tablename__ = "trusted_users"

    group_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    added_by: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[int] = mapped_column(BigInteger, default=0)


class BotUser(Base):
    """Пользователи, которые сами запустили бота в личке (им можно писать)."""

    __tablename__ = "bot_users"

    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    started_at: Mapped[int] = mapped_column(BigInteger, default=0)


class MemberState(Base):
    """Состояние пользователя в конкретной группе."""

    __tablename__ = "member_states"

    group_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    flood_state: Mapped[str] = mapped_column(String(16), default="normal")  # normal | suspicious
    last_sub_block_at: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    updated_at: Mapped[int] = mapped_column(BigInteger, default=0)


class Captcha(Base):
    __tablename__ = "captchas"
    __table_args__ = (Index("ix_captcha_member", "group_id", "user_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # случайный токен
    group_id: Mapped[int] = mapped_column(BigInteger)
    user_id: Mapped[int] = mapped_column(BigInteger)
    question: Mapped[str] = mapped_column(String(64))
    options: Mapped[str] = mapped_column(String(255))  # через запятую
    answer_idx: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending|solved|failed|expired
    created_at: Mapped[int] = mapped_column(BigInteger)
    expires_at: Mapped[int] = mapped_column(BigInteger)


class Punishment(Base):
    """История наказаний."""

    __tablename__ = "punishments"
    __table_args__ = (Index("ix_punish_member", "group_id", "user_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    group_id: Mapped[int] = mapped_column(BigInteger)
    user_id: Mapped[int] = mapped_column(BigInteger)
    kind: Mapped[str] = mapped_column(String(32))  # captcha | mute | captcha_failed | ad | mod_*
    reason: Mapped[str] = mapped_column(String(255), default="")
    duration: Mapped[int | None] = mapped_column(Integer, nullable=True)  # секунды
    created_at: Mapped[int] = mapped_column(BigInteger)


class KnownUser(Base):
    """@username -> ID для команд модерации («мут @user»): Telegram не даёт
    ботам искать пользователей по username, поэтому запоминаем тех, кто писал."""

    __tablename__ = "known_users"

    username: Mapped[str] = mapped_column(String(64), primary_key=True)  # в нижнем регистре
    user_id: Mapped[int] = mapped_column(BigInteger, index=True)
    updated_at: Mapped[int] = mapped_column(BigInteger, default=0)


class KeyValue(Base):
    """Служебные значения (страница справки в Telegraph и т.п.)."""

    __tablename__ = "kv"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text)


class StaffRank(Base):
    """Ранг модерации, назначенный в боте. 0 — ранг снят явно
    (например, у администратора Telegram, которому не нужны команды)."""

    __tablename__ = "staff_ranks"

    group_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    rank: Mapped[int] = mapped_column(Integer)
    name: Mapped[str | None] = mapped_column(String(128), nullable=True)  # имя на момент назначения
    assigned_by: Mapped[int] = mapped_column(BigInteger)
    updated_at: Mapped[int] = mapped_column(BigInteger, default=0)


class Warn(Base):
    """Предупреждение. Действует до until (старые записи без until — 30 дней);
    истёкшие просто не учитываются."""

    __tablename__ = "warns"
    __table_args__ = (Index("ix_warn_member", "group_id", "user_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    group_id: Mapped[int] = mapped_column(BigInteger)
    user_id: Mapped[int] = mapped_column(BigInteger)
    issued_by: Mapped[int] = mapped_column(BigInteger)
    name: Mapped[str | None] = mapped_column(String(128), nullable=True)  # имя наказанного — для «предлист»
    reason: Mapped[str] = mapped_column(String(255), default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[int] = mapped_column(BigInteger)
    until: Mapped[int | None] = mapped_column(BigInteger, nullable=True)  # когда перестаёт действовать


class AdMark(Base):
    """Чужая Telegram-ссылка («name» или «+invite»), удалённая как реклама в группе.
    Встретилась в двух разных группах — дальше удаляется сразу (обучение)."""

    __tablename__ = "ad_marks"

    target: Mapped[str] = mapped_column(String(64), primary_key=True)  # в нижнем регистре
    group_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    bot_id: Mapped[int] = mapped_column(BigInteger)  # кто разместил
    created_at: Mapped[int] = mapped_column(BigInteger)


class GroupMember(Base):
    """Кто писал в группе (для «/all»): Telegram не даёт ботам список участников."""

    __tablename__ = "group_members"
    __table_args__ = (Index("ix_group_members_seen", "group_id", "last_seen"),)

    group_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    name: Mapped[str] = mapped_column(String(128), default="")
    last_seen: Mapped[int] = mapped_column(BigInteger, default=0)


class _Sanction:
    """Кто сейчас забанен или замьючен. Telegram не отдаёт боту такие списки,
    поэтому бот ведёт их сам: свои наказания и события chat_member (вручную в
    Telegram и другими ботами). Истёкшие по сроку просто не показываются."""

    group_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    until: Mapped[int] = mapped_column(BigInteger, default=0)  # 0 — навсегда
    reason: Mapped[str] = mapped_column(String(255), default="")
    banned_by: Mapped[int | None] = mapped_column(BigInteger, nullable=True)  # кто наказал
    created_at: Mapped[int] = mapped_column(BigInteger)


class Ban(_Sanction, Base):
    __tablename__ = "bans"


class Mute(_Sanction, Base):
    __tablename__ = "mutes"


class Wallet(Base):
    """Баланс Luna. Один кошелёк на пользователя, независимо от групп."""

    __tablename__ = "wallets"

    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    balance: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    updated_at: Mapped[int] = mapped_column(BigInteger, default=0)


class LunaTx(Base):
    """История Luna: покупки, ставки и выигрыши. amount — со знаком."""

    __tablename__ = "luna_tx"
    __table_args__ = (Index("ix_luna_user", "user_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger)
    amount: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(32))  # purchase | duel_win | duel_loss | ...
    reason: Mapped[str] = mapped_column(String(255), default="")
    # ID платежа Telegram: защита от повторного зачисления.
    external_id: Mapped[str | None] = mapped_column(String(128), nullable=True, unique=True)
    created_at: Mapped[int] = mapped_column(BigInteger)
