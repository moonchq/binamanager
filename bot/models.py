"""Таблицы PostgreSQL и SQLite (SQLAlchemy 2.x, декларативный стиль)."""

from __future__ import annotations

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Group(Base):
    """Управляемая группа и её настройки."""

    __tablename__ = "groups"

    chat_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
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
    command_prefixes: Mapped[str] = mapped_column(String(2), default="!.", server_default="!.")
    bare_commands: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    ads_level: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    ads_observe: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    ads_allow: Mapped[str] = mapped_column(Text, default="", server_default="")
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
    marriage_price: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    marriage_auto: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    rules_text: Mapped[str | None] = mapped_column(Text)
    invite_link: Mapped[str | None] = mapped_column(String(128), nullable=True)
    # Свои права группы («доступ бан 5»): JSON {ключ: ранг}. Пусто — по умолчанию (REQUIRED).
    perms: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Какой бот управляет группой: NULL — основной бот (для старых данных).
    owner_bot_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    # Кто подключил группу (ID и имя на момент подключения).
    added_by: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    added_by_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    # Кто добавил именно этого бота в группу (из my_chat_member; может быть неизвестен).
    bot_added_by: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    bot_added_by_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[int] = mapped_column(BigInteger, default=0)
    # ---------- система призывов (ALL Mention) ----------
    mention_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    # Пауза между призывами одной группы, секунды (0 — без паузы).
    mention_cooldown: Mapped[int] = mapped_column(Integer, default=300, server_default="300")
    mention_media_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    # Категория участников: active — писавшие за mention_window_days; all — все известные.
    mention_category: Mapped[str] = mapped_column(String(16), default="active", server_default="active")
    mention_window_days: Mapped[int] = mapped_column(Integer, default=30, server_default="30")
    mention_exclude_admins: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    mention_exclude_bots: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    mention_exclude_blacklist: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    mention_respect_optout: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    # 0 — без искусственного ограничения (режут только лимиты Telegram).
    mention_max_people: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # Интервал между сообщениями призыва, секунды.
    mention_interval: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    # JSON-список ID администраторов, которым лично разрешён призыв.
    mention_allowed_ids: Mapped[str | None] = mapped_column(Text, nullable=True)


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

    group_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    added_by: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[int] = mapped_column(BigInteger, default=0)


class BotUser(Base):
    """Пользователи, которые сами запустили бота в личке (им можно писать)."""

    __tablename__ = "bot_users"

    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    started_at: Mapped[int] = mapped_column(BigInteger, default=0)
    first_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    username: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)


class MemberState(Base):
    """Состояние пользователя в конкретной группе."""

    __tablename__ = "member_states"

    group_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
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

    group_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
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


class AdDeletion(Base):
    """Только счётчик удалений, без связи с нарушениями и пользователями."""

    __tablename__ = "ad_deletions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    group_id: Mapped[int] = mapped_column(BigInteger, index=True)
    created_at: Mapped[int] = mapped_column(BigInteger, index=True)


class AdMark(Base):
    """Подтверждённые цели удалённых объявлений. Сами по себе не вызывают удаление."""

    __tablename__ = "ad_marks"

    target: Mapped[str] = mapped_column(String(64), primary_key=True)  # в нижнем регистре
    group_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    bot_id: Mapped[int] = mapped_column(BigInteger)  # кто разместил
    created_at: Mapped[int] = mapped_column(BigInteger)


class Duel(Base):
    __tablename__ = "duels"
    __table_args__ = (
        Index("ix_duel_group_status", "group_id", "status"),
        Index("ix_duel_deadline", "status", "deadline"),
        Index("ix_duel_render", "render_after"),
    )

    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    group_id: Mapped[int] = mapped_column(BigInteger)
    bot_id: Mapped[int] = mapped_column(BigInteger)
    message_id: Mapped[int | None] = mapped_column(BigInteger)
    thread_id: Mapped[int | None] = mapped_column(BigInteger)
    new_screen: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    first_id: Mapped[int] = mapped_column(BigInteger)
    second_id: Mapped[int] = mapped_column(BigInteger)
    first_name: Mapped[str] = mapped_column(String(128))
    second_name: Mapped[str] = mapped_column(String(128))
    stake: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(12))
    deadline: Mapped[int] = mapped_column(BigInteger)
    revision: Mapped[int] = mapped_column(Integer, default=0)
    render_after: Mapped[int | None] = mapped_column(BigInteger)
    turn: Mapped[int] = mapped_column(Integer, default=0)
    chamber: Mapped[int] = mapped_column(Integer, default=0)
    bullets: Mapped[int] = mapped_column(Integer, default=0)
    spins: Mapped[int] = mapped_column(Integer, default=0)
    event: Mapped[str] = mapped_column(String(16), default="")
    automatic: Mapped[bool] = mapped_column(Boolean, default=False)

    def player(self, slot: int) -> int:
        return self.first_id if slot == 0 else self.second_id


class DuelStats(Base):
    __tablename__ = "duel_stats"

    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    wins: Mapped[int] = mapped_column(BigInteger, default=0)
    losses: Mapped[int] = mapped_column(BigInteger, default=0)


class DuelChatStats(Base):
    __tablename__ = "duel_chat_stats"

    group_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    wins: Mapped[int] = mapped_column(BigInteger, default=0)
    losses: Mapped[int] = mapped_column(BigInteger, default=0)


class Marriage(Base):
    __tablename__ = "marriages"
    __table_args__ = (
        CheckConstraint("first_id < second_id", name="marriage_ordered_pair"),
        Index("ix_marriage_first", "group_id", "first_id"),
        Index("ix_marriage_second", "group_id", "second_id"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    group_id: Mapped[int] = mapped_column(BigInteger)
    first_id: Mapped[int] = mapped_column(BigInteger)
    second_id: Mapped[int] = mapped_column(BigInteger)
    first_name: Mapped[str] = mapped_column(String(128))
    second_name: Mapped[str] = mapped_column(String(128))
    started_at: Mapped[int] = mapped_column(BigInteger)
    expires_at: Mapped[int] = mapped_column(BigInteger)
    ended_at: Mapped[int | None] = mapped_column(BigInteger)


class GroupMember(Base):
    """Кто писал в группе (для «/all»): Telegram не даёт ботам список участников."""

    __tablename__ = "group_members"
    __table_args__ = (Index("ix_group_members_seen", "group_id", "last_seen"),)

    group_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    name: Mapped[str] = mapped_column(String(128), default="")
    username: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_bot: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    first_seen: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    last_seen: Mapped[int] = mapped_column(BigInteger, default=0)
    joined_at: Mapped[int | None] = mapped_column(BigInteger)
    last_message_at: Mapped[int | None] = mapped_column(BigInteger)


class UserActivity(Base):
    """Сообщения пользователя по дням — для статистики в профиле."""

    __tablename__ = "user_activity"
    __table_args__ = (Index("ix_user_activity_user_day", "user_id", "day"),)

    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    group_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    day: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)  # unixtime // 86400
    messages: Mapped[int] = mapped_column(Integer, default=0)


class MentionTemplate(Base):
    """Шаблон призыва: отдельный для каждой группы."""

    __tablename__ = "mention_templates"
    __table_args__ = (UniqueConstraint("group_id", "name", name="uq_mention_template_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    group_id: Mapped[int] = mapped_column(BigInteger, index=True)
    name: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(200), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    emoji: Mapped[str] = mapped_column(String(32), default="📢")
    # Оформление: banner (эмодзи + жирный заголовок + текст) | plain | compact.
    style: Mapped[str] = mapped_column(String(16), default="banner")
    # Как показывать упоминания: auto (username, иначе HTML-ссылка) | links (всегда ссылка).
    mention_mode: Mapped[str] = mapped_column(String(16), default="auto")
    # inline — заголовок и упоминания вместе; separate — заголовок отдельно.
    layout: Mapped[str] = mapped_column(String(16), default="inline")
    media_kind: Mapped[str | None] = mapped_column(String(16), nullable=True)
    media_file_id: Mapped[str | None] = mapped_column(String(256), nullable=True)
    created_by: Mapped[int] = mapped_column(BigInteger, default=0)
    created_at: Mapped[int] = mapped_column(BigInteger, default=0)
    updated_at: Mapped[int] = mapped_column(BigInteger, default=0)


class MentionOptOut(Base):
    """Участник сам отказался от массовых призывов в группе."""

    __tablename__ = "mention_optouts"

    group_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    created_at: Mapped[int] = mapped_column(BigInteger, default=0)


class MentionExclusion(Base):
    """Ручной чёрный список призывов (не звать этого участника)."""

    __tablename__ = "mention_exclusions"

    group_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    added_by: Mapped[int] = mapped_column(BigInteger, default=0)
    created_at: Mapped[int] = mapped_column(BigInteger, default=0)


class MentionLog(Base):
    """История призывов: кто, сколько нашёл, сколько отправил, ошибки."""

    __tablename__ = "mention_logs"
    __table_args__ = (Index("ix_mention_logs_group", "group_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    group_id: Mapped[int] = mapped_column(BigInteger)
    actor_id: Mapped[int] = mapped_column(BigInteger)
    actor_name: Mapped[str] = mapped_column(String(128), default="")
    template_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    found_count: Mapped[int] = mapped_column(Integer, default=0)
    sent_count: Mapped[int] = mapped_column(Integer, default=0)
    message_count: Mapped[int] = mapped_column(Integer, default=0)
    error_count: Mapped[int] = mapped_column(Integer, default=0)
    media_kind: Mapped[str | None] = mapped_column(String(16), nullable=True)
    text_preview: Mapped[str | None] = mapped_column(String(255), nullable=True)
    coverage_known: Mapped[int] = mapped_column(Integer, default=0)
    coverage_total: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[int] = mapped_column(BigInteger, default=0)


class _Sanction:
    """Кто сейчас забанен или замьючен. Telegram не отдаёт боту такие списки,
    поэтому бот ведёт их сам: свои наказания и события chat_member (вручную в
    Telegram и другими ботами). Истёкшие по сроку просто не показываются."""

    group_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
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
    __table_args__ = (CheckConstraint("balance >= 0", name="wallet_balance_nonnegative"),)

    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    balance: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    updated_at: Mapped[int] = mapped_column(BigInteger, default=0)


class StarOrder(Base):
    """Снимок заказа. ID ботов — Telegram ID, независимы от удаления персонального бота."""

    __tablename__ = "star_orders"
    __table_args__ = (
        CheckConstraint("amount > 0 AND stars > 0", name="star_order_positive"),
        Index("ix_star_receipts", "notify_at"),
    )
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    source_bot_id: Mapped[int] = mapped_column(BigInteger)
    receiver_bot_id: Mapped[int] = mapped_column(BigInteger)
    user_id: Mapped[int] = mapped_column(BigInteger)
    product: Mapped[str] = mapped_column(String(24))
    amount: Mapped[int] = mapped_column(Integer)
    stars: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20))
    checkout_id: Mapped[str | None] = mapped_column(Text)
    charge_id: Mapped[str | None] = mapped_column(Text, unique=True)
    created_at: Mapped[int] = mapped_column(BigInteger)
    notify_at: Mapped[int | None] = mapped_column(BigInteger)


class LunaTx(Base):
    """История Luna: покупки, ставки и выигрыши. amount — со знаком."""

    __tablename__ = "luna_tx"
    __table_args__ = (Index("ix_luna_user", "user_id", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("wallets.user_id"))
    amount: Mapped[int] = mapped_column(BigInteger)
    kind: Mapped[str] = mapped_column(String(32))  # purchase | duel_win | duel_loss | ...
    reason: Mapped[str] = mapped_column(String(255), default="")
    # ID платежа Telegram: защита от повторного зачисления.
    external_id: Mapped[str | None] = mapped_column(Text, nullable=True, unique=True)
    created_at: Mapped[int] = mapped_column(BigInteger)


class PunishmentSetting(Base):
    """Настройки наказаний для каждого типа нарушения в каждой группе."""

    __tablename__ = "punishment_settings"
    __table_args__ = (
        Index("ix_punish_setting_group", "group_id"),
        Index("ix_punish_setting_kind", "violation_kind"),
        UniqueConstraint("group_id", "violation_kind", name="uq_punish_setting_group_kind"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    group_id: Mapped[int] = mapped_column(BigInteger)
    # Тип нарушения: mat | nsfw | flood | ad | other
    violation_kind: Mapped[str] = mapped_column(String(32))
    # Действие по умолчанию (используется, если levels пуст): delete_only | warn | mute |
    # ban | delete_warn | delete_mute | delete_ban
    action: Mapped[str] = mapped_column(String(32), default="delete_only")
    # Длительность мута в секундах (для мутов и банов)
    mute_duration: Mapped[int] = mapped_column(Integer, default=3600)  # 1 час по умолчанию
    # Длительность бана в секундах (0 = навсегда)
    ban_duration: Mapped[int] = mapped_column(Integer, default=0)
    # Количество предупреждений до наказания (для режима warn)
    warn_limit: Mapped[int] = mapped_column(Integer, default=1)
    # Сброс счётчика нарушений через N секунд (0 = никогда)
    reset_interval: Mapped[int] = mapped_column(Integer, default=0)
    # Лестница наказаний по номерам нарушений (JSON-список уровней), например
    # [{"action":"warn"},{"action":"mute","mute_duration":3600},...]. Пусто — action.
    levels: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Включено ли для этого типа нарушений
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[int] = mapped_column(BigInteger, default=0)
    updated_at: Mapped[int] = mapped_column(BigInteger, default=0)


class PunishmentHistory(Base):
    """История нарушений для отслеживания повторных нарушений."""

    __tablename__ = "punishment_history"
    __table_args__ = (
        Index("ix_punish_hist_member", "group_id", "user_id", "created_at"),
        Index("ix_punish_hist_kind", "violation_kind"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    group_id: Mapped[int] = mapped_column(BigInteger)
    user_id: Mapped[int] = mapped_column(BigInteger)
    # Тип нарушения: mat | nsfw | flood | ad | other
    violation_kind: Mapped[str] = mapped_column(String(32))
    # Номер нарушения (для настройки разных наказаний)
    violation_number: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(255), default="")
    # Дата истечения срока действия нарушения для сброса счётчика
    expires_at: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[int] = mapped_column(BigInteger)


class PersonalBot(Base):
    """Персональный бот пользователя."""

    __tablename__ = "personal_bots"
    __table_args__ = (UniqueConstraint("owner_id", "bot_token_hash", name="uq_personal_bot_token"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[int] = mapped_column(BigInteger)
    # Хеш токена для проверки и безопасности
    bot_token_hash: Mapped[str] = mapped_column(String(128))
    # Имя бота
    bot_name: Mapped[str] = mapped_column(String(128))
    # Username бота
    bot_username: Mapped[str] = mapped_column(String(64))
    # Токен (зашифрованный)
    encrypted_token: Mapped[str] = mapped_column(Text)
    # ID бота в Telegram
    telegram_bot_id: Mapped[int] = mapped_column(BigInteger, unique=True)
    # Активен ли бот
    # NULL — бессрочный тариф или подключение, оплаченное до введения тарифов.
    subscription_until: Mapped[int | None] = mapped_column(BigInteger)
    subscription_reminder_days: Mapped[int | None] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Описание бота
    description: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[int] = mapped_column(BigInteger, default=0)
    updated_at: Mapped[int] = mapped_column(BigInteger, default=0)
    # Состояние рантайма: stopped | starting | running | restarting | error
    runtime_status: Mapped[str] = mapped_column(String(24), default="stopped", server_default="stopped")
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_started_at: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    last_stopped_at: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    restart_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class BotError(Base):
    """Журнал ошибок персонального бота (без секретов и токенов)."""

    __tablename__ = "bot_errors"
    __table_args__ = (Index("ix_bot_errors_bot", "bot_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bot_id: Mapped[int] = mapped_column(BigInteger)
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[int] = mapped_column(BigInteger, default=0)


class BotGroup(Base):
    """Группа для персонального бота."""

    __tablename__ = "bot_groups"
    __table_args__ = (
        Index("ix_bot_group_bot", "bot_id"),
        Index("ix_bot_group_group", "group_id"),
        UniqueConstraint("bot_id", "group_id", name="uq_bot_group_bot_group"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bot_id: Mapped[int] = mapped_column(BigInteger)
    group_id: Mapped[int] = mapped_column(BigInteger)
    # ID группы в Telegram
    telegram_group_id: Mapped[int] = mapped_column(BigInteger)
    # Название группы
    group_title: Mapped[str] = mapped_column(String(255))
    # Настройки для этой группы (JSON)
    settings: Mapped[str | None] = mapped_column(Text, nullable=True)


class BotJoinEvent(Base):
    """Pending/last Telegram event that added a bot before a group was connected."""

    __tablename__ = "bot_join_events"

    chat_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    user_id: Mapped[int] = mapped_column(BigInteger)
    user_name: Mapped[str] = mapped_column(String(128), default="")
    created_at: Mapped[int] = mapped_column(BigInteger, default=0)
    # Время добавления
    added_at: Mapped[int] = mapped_column(BigInteger, default=0)
    # Последняя ошибка
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)


class BotTransaction(Base):
    """Транзакции создания персональных ботов."""

    __tablename__ = "bot_transactions"
    __table_args__ = (
        Index("ix_bot_tx_user", "user_id", "created_at"),
        Index("ix_bot_tx_external", "external_id", unique=True),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger)
    # Внешний ID транзакции (для защиты от повторного списания)
    external_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    # Количество лун
    amount: Mapped[int] = mapped_column(BigInteger)
    # Тип транзакции: bot_creation | refund
    kind: Mapped[str] = mapped_column(String(32))
    # ID созданного бота (если применимо)
    bot_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Статус: pending | completed | failed | refunded
    status: Mapped[str] = mapped_column(String(32), default="pending")
    # Дополнительные данные (JSON). Атрибут назван meta: metadata занято SQLAlchemy.
    meta: Mapped[str | None] = mapped_column("metadata", Text, nullable=True)
    created_at: Mapped[int] = mapped_column(BigInteger, default=0)


class OwnerChat(Base):
    __tablename__ = "owner_chats"

    bot_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    chat_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    title: Mapped[str] = mapped_column(String(255))


class OwnerAccess(Base):
    __tablename__ = "owner_access"

    token: Mapped[str] = mapped_column(String(24), primary_key=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, unique=True)
    owner_id: Mapped[int] = mapped_column(BigInteger)
    creator_id: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(12))
    until: Mapped[int] = mapped_column(BigInteger)
    admin_issued: Mapped[bool] = mapped_column(Boolean, default=False)


class OwnerAudit(Base):
    __tablename__ = "owner_audit"
    __table_args__ = (Index("ix_owner_audit_chat", "chat_id", "id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    chat_id: Mapped[int] = mapped_column(BigInteger)
    actor_id: Mapped[int] = mapped_column(BigInteger)
    creator_id: Mapped[int] = mapped_column(BigInteger)
    action: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[int] = mapped_column(BigInteger)


class OwnerBroadcast(Base):
    __tablename__ = "owner_broadcasts"
    __table_args__ = (Index("ix_owner_broadcast_due", "status", "due_at"),)

    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    owner_id: Mapped[int] = mapped_column(BigInteger)
    bot_id: Mapped[int] = mapped_column(BigInteger)
    audience: Mapped[str] = mapped_column(String(8))
    source_ids: Mapped[list[int]] = mapped_column(JSON)
    buttons: Mapped[list[list[str]]] = mapped_column(JSON)
    due_at: Mapped[int] = mapped_column(BigInteger)
    repeat_seconds: Mapped[int] = mapped_column(Integer)
    delete_seconds: Mapped[int] = mapped_column(Integer)
    pin: Mapped[bool] = mapped_column(Boolean)
    status: Mapped[str] = mapped_column(String(12))
    cycle: Mapped[int] = mapped_column(Integer)


class OwnerDelivery(Base):
    __tablename__ = "owner_deliveries"
    __table_args__ = (Index("ix_owner_delivery_due", "status", "delete_at"),)

    broadcast_id: Mapped[str] = mapped_column(String(24), primary_key=True)
    cycle: Mapped[int] = mapped_column(Integer, primary_key=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    status: Mapped[str] = mapped_column(String(12))
    message_ids: Mapped[list[int]] = mapped_column(JSON)
    delete_at: Mapped[int | None] = mapped_column(BigInteger)


class TimedLuna(Base):
    __tablename__ = "owner_timed_luna"

    id: Mapped[str] = mapped_column(String(24), primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger)
    amount: Mapped[int] = mapped_column(BigInteger)
    due_at: Mapped[int] = mapped_column(BigInteger, index=True)
    done: Mapped[bool] = mapped_column(Boolean, default=False)
