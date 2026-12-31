"""Система массового призыва (ALL Mention).

Telegram Bot API не отдаёт ботам список участников группы, поэтому база
участников накапливается из сообщений и событий chat_member (см.
Repository.note_member). Здесь — выборка с фильтрами, умные упоминания,
разбиение на безопасные сообщения, отправка с паузой/повтором при 429 и
честная оценка охвата (сколько знаем / сколько всего в группе).

Сервис не блокирует цикл событий: паузы — это asyncio.sleep, отправка в
одну группу сериализуется asyncio.Lock (очередь), разные группы независимы."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from dataclasses import dataclass
from typing import Any

from aiogram.exceptions import TelegramNetworkError, TelegramRetryAfter

from .. import emoji as ce
from .. import texts
from ..models import Group, MentionTemplate
from ..rich import esc, mention

log = logging.getLogger(__name__)

MEDIA_KINDS = ("photo", "video", "animation", "voice", "audio", "document", "sticker", "video_note")
CAPTION_KINDS = frozenset({"photo", "video", "animation", "voice", "audio", "document"})
TEXT_LIMIT = 4096
CAPTION_LIMIT = 1024
# Telegram допускает до 100 entities; оставляем запас на разметку заголовка.
MAX_ENTITIES = 90
MAX_RETRIES = 3
MAX_WAIT = 60
NO_CAPTION_KINDS = frozenset({"sticker", "video_note"})

# Настоящий Telegram username: латиница/цифры/подчёркивание, 4–32 символа.
# Фиктивные имена не придумываем: если username не сохранён — HTML-ссылка по ID.
USERNAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{3,31}$")

TEMPLATE_MODES = {"auto", "links", "username", "usernames"}
TEMPLATE_LAYOUTS = {"inline", "separate"}
TEMPLATE_STYLES = {"banner", "plain", "compact"}


@dataclass(frozen=True)
class MemberCandidate:
    user_id: int
    name: str
    username: str | None = None
    is_bot: bool = False
    last_seen: int = 0


@dataclass(frozen=True)
class MediaRef:
    kind: str
    file_id: str


@dataclass(frozen=True)
class HeaderSpec:
    actor_html: str
    title: str = ""
    body: str = ""
    emoji: str = "📢"
    style: str = "banner"
    extra: str = ""
    template_name: str | None = None


@dataclass
class PlannedMessage:
    text: str = ""
    mentions: int = 0
    media_kind: str | None = None
    media_file_id: str | None = None
    caption_fallback: bool = False


@dataclass
class SummonResult:
    found: int = 0
    sent: int = 0
    messages: int = 0
    errors: int = 0
    planned: int = 0
    coverage_known: int = 0
    coverage_total: int | None = None


# ---------- разбор данных ----------
def parse_allowed_ids(raw: str | None) -> list[int]:
    """JSON-список ID, которым лично разрешён призыв (битые данные не роняют бота)."""
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return []
    if not isinstance(data, list):
        return []
    out: list[int] = []
    for item in data:
        try:
            uid = int(item)
        except (TypeError, ValueError):
            continue
        if uid > 0 and uid not in out:
            out.append(uid)
    return out


def dump_allowed_ids(ids: list[int]) -> str | None:
    clean = sorted({int(i) for i in ids if int(i) > 0})
    return json.dumps(clean) if clean else None


def media_from_message(message: Any) -> MediaRef | None:
    """Медиа из сообщения (фото — самый большой размер), по file_id."""
    ct = getattr(message, "content_type", None)
    if ct in MEDIA_KINDS:
        obj = getattr(message, ct, None)
        if ct == "photo" and obj:
            obj = obj[-1]
        file_id = getattr(obj, "file_id", None) if obj is not None else None
        if file_id:
            return MediaRef(ct, file_id)
    # Некоторые старые/нестандартные объекты: ищем по атрибутам.
    for kind in MEDIA_KINDS:
        obj = getattr(message, kind, None)
        if obj is None:
            continue
        if kind == "photo" and obj:
            obj = obj[-1]
        file_id = getattr(obj, "file_id", None)
        if file_id:
            return MediaRef(kind, file_id)
    return None


def media_from_command(message: Any) -> MediaRef | None:
    """Медиа команды: своё или из сообщения, на которое ответил администратор
    (так работают стикеры и кружки — у них в Telegram нет подписи)."""
    own = media_from_message(message)
    if own is not None:
        return own
    reply = getattr(message, "reply_to_message", None)
    if reply is not None and getattr(reply, "forum_topic_created", None) is None:
        return media_from_message(reply)
    return None


# ---------- шаблоны: разбор ввода из панели ----------
_KEY_ALIASES = {
    "название": "name",
    "имя": "name",
    "name": "name",
    "заголовок": "title",
    "title": "title",
    "текст": "body",
    "body": "body",
    "основной текст": "body",
    "эмодзи": "emoji",
    "emoji": "emoji",
    "режим": "mention_mode",
    "упоминания": "mention_mode",
    "mode": "mention_mode",
    "mention_mode": "mention_mode",
    "показ": "layout",
    "вид": "layout",
    "layout": "layout",
    "стиль": "style",
    "оформление": "style",
    "style": "style",
}


def _norm_mode(value: str) -> str | None:
    v = value.strip().lower()
    if v in ("auto", "авто", "username", "usernames", "юзернейм", "юзернеймы"):
        return "auto"
    if v in ("links", "link", "links_only", "ссылки", "ссылка", "html"):
        return "links"
    return None


def _norm_layout(value: str) -> str | None:
    v = value.strip().lower()
    if v in ("inline", "вместе", "одним"):
        return "inline"
    if v in ("separate", "отдельно", "раздельно"):
        return "separate"
    return None


def _norm_style(value: str) -> str | None:
    v = value.strip().lower()
    if v in ("banner", "баннер"):
        return "banner"
    if v in ("plain", "просто", "обычный"):
        return "plain"
    if v in ("compact", "компакт", "компактный"):
        return "compact"
    return None


def parse_template_input(raw: str | None) -> tuple[dict | None, str | None]:
    """Разбирает описание шаблона. Два формата:
    * строки «ключ: значение» (название, заголовок, текст, эмодзи, режим, показ, стиль);
    * одна строка: Название | Заголовок | Текст | эмодзи | режим | показ | стиль.
    Возвращает (данные, ошибка)."""
    text = (raw or "").strip()
    if not text:
        return None, texts.MENTIONS_TEMPLATE_EMPTY
    fields: dict[str, str] = {}
    first = text.splitlines()[0]
    m = re.match(r"^\s*([A-Za-zА-Яа-яЁё ]{2,20})\s*:\s*(.*)$", first)
    if m and m.group(1).strip().lower() in _KEY_ALIASES:
        current: str | None = None
        for line in text.splitlines():
            km = re.match(r"^\s*([A-Za-zА-Яа-яЁё ]{2,20})\s*:\s*(.*)$", line)
            if km and km.group(1).strip().lower() in _KEY_ALIASES:
                current = _KEY_ALIASES[km.group(1).strip().lower()]
                fields[current] = km.group(2).strip()
            elif current == "body":
                fields["body"] = (fields.get("body", "") + "\n" + line).strip()
            elif current is not None:
                fields[current] = (fields.get(current, "") + " " + line.strip()).strip()
            else:
                return None, texts.MENTIONS_TEMPLATE_BAD_LINE
    else:
        parts = [p.strip() for p in text.split("|")]
        if len(parts) < 2:
            return None, texts.MENTIONS_TEMPLATE_FORMAT
        fields["name"] = parts[0]
        fields["title"] = parts[1]
        fields["body"] = parts[2] if len(parts) > 2 else ""
        if len(parts) > 3:
            fields["emoji"] = parts[3]
        if len(parts) > 4:
            fields["mention_mode"] = parts[4]
        if len(parts) > 5:
            fields["layout"] = parts[5]
        if len(parts) > 6:
            fields["style"] = parts[6]

    name = (fields.get("name") or "").strip().lstrip("@").lower()[:64]
    title = (fields.get("title") or "").strip()
    body = (fields.get("body") or "").strip()
    if not name:
        return None, texts.MENTIONS_TEMPLATE_NO_NAME
    if "|" in name or ":" in name:
        return None, texts.MENTIONS_TEMPLATE_BAD_NAME
    if not title:
        return None, texts.MENTIONS_TEMPLATE_NO_TITLE
    if len(title) > 200:
        return None, texts.MENTIONS_TEMPLATE_LONG_TITLE
    if len(body) > 4000:
        return None, texts.MENTIONS_TEMPLATE_LONG_BODY
    emoji = (fields.get("emoji") or "📢").strip()[:16] or "📢"
    mode = _norm_mode(fields.get("mention_mode") or "auto")
    if mode is None:
        return None, texts.MENTIONS_TEMPLATE_BAD_MODE
    layout = _norm_layout(fields.get("layout") or "inline")
    if layout is None:
        return None, texts.MENTIONS_TEMPLATE_BAD_LAYOUT
    style = _norm_style(fields.get("style") or "banner")
    if style is None:
        return None, texts.MENTIONS_TEMPLATE_BAD_STYLE
    return {
        "name": name,
        "title": title,
        "body": body,
        "emoji": emoji,
        "mention_mode": mode,
        "layout": layout,
        "style": style,
    }, None


# ---------- текст и упоминания ----------
def render_mention(member: MemberCandidate, mode: str = "auto") -> str:
    """Приоритет: username (если известен и корректен) → HTML-ссылка tg://user.
    Никаких выдуманных username: без настоящего имени — ссылка «ID …»."""
    uname = (member.username or "").lstrip("@").lower()
    if mode != "links" and USERNAME_RE.match(uname):
        return f"@{esc(uname)}"
    name = member.name or f"ID {member.user_id}"
    return mention(member.user_id, name)


def _fit_escaped(text: str, max_len: int) -> str:
    """HTML-экранированный текст не длиннее max_len (не режем сущности пополам)."""
    if max_len <= 1:
        return ""
    escaped = esc(text)
    if len(escaped) <= max_len:
        return escaped
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if len(esc(text[:mid])) <= max_len - 1:
            lo = mid
        else:
            hi = mid - 1
    return esc(text[:lo]) + "…"


def render_header(spec: HeaderSpec) -> str:
    """Заголовок призыва. Без шаблона — прежний вид «кто зовёт всех»."""
    if spec.template_name is None:
        head = f"{ce.MEGAPHONE} <b>{spec.actor_html} зовёт всех</b>"
        if spec.extra:
            head += f": {_fit_escaped(spec.extra, 1200)}"
        return head
    emoji = esc(spec.emoji or "📢")
    title = _fit_escaped(spec.title or texts.MENTIONS_TEMPLATE_DEFAULT_TITLE, 280)
    body = ""
    if spec.body or spec.extra:
        body = _fit_escaped(spec.body, 1800)
        if spec.extra:
            extra = _fit_escaped(spec.extra, 700)
            body = (body + "\n" if body else "") + extra
    style = spec.style if spec.style in TEMPLATE_STYLES else "banner"
    if style == "plain":
        out = f"<b>{title}</b>" + (f"\n{body}" if body else "")
    elif style == "compact":
        out = f"{emoji} <b>{title}</b>" + (f" — {body}" if body else "")
    else:
        out = f"{emoji} <b>{title}</b>" + (f"\n{body}" if body else "")
    return out + f"\n<i>— {spec.actor_html}</i>"


def _pack_tokens(
    tokens: list[str], limit: int, prefix: str = "", max_entities: int = MAX_ENTITIES
) -> list[tuple[str, int]]:
    """Собирает упоминания в сообщения: не длиннее limit, не больше
    max_entities, имена/токены не разрезаются посередине."""
    if not tokens:
        if not prefix:
            return []
        return [(prefix if len(prefix) <= limit else prefix[: max(0, limit - 1)] + "…", 0)]
    out: list[tuple[str, int]] = []
    i = 0
    cur_prefix = prefix
    if cur_prefix:
        if len(cur_prefix) > limit - 2:
            out.append((cur_prefix[: max(0, limit - 1)] + "…", 0))
            cur_prefix = ""
        elif len(cur_prefix) + 1 + len(tokens[0]) > limit:
            out.append((cur_prefix, 0))
            cur_prefix = ""
    while i < len(tokens):
        budget = limit - (len(cur_prefix) + 1 if cur_prefix else 0)
        # Заголовок занимает несколько entities (b/i/emoji); оставляем запас.
        max_tokens = max(1, max_entities - (5 if cur_prefix else 0))
        parts: list[str] = []
        length = 0
        while i < len(tokens) and len(parts) < max_tokens:
            tok = tokens[i]
            add = len(tok) + (2 if parts else 0)
            if parts and length + add > budget:
                break
            if not parts and add > budget:
                if cur_prefix:
                    # Заголовок не поместился вместе с первым упоминанием — отдельно.
                    out.append((cur_prefix, 0))
                    cur_prefix = ""
                    budget = limit
                    max_tokens = max_entities
                    continue
                # Один токен длиннее лимита (почти невозможно: имя ≤128): отдельным сообщением.
                parts.append(tok)
                length = len(tok)
                i += 1
                break
            parts.append(tok)
            length += add
            i += 1
        if not parts:
            # Страховка от зацикливания.
            parts = [tokens[i]]
            i += 1
        body = ", ".join(parts)
        text = f"{cur_prefix}\n{body}" if cur_prefix else body
        out.append((text, len(parts)))
        cur_prefix = ""
    return out


def _text_plan(header: str, tokens: list[str], layout: str) -> list[PlannedMessage]:
    if layout == "separate":
        out: list[PlannedMessage] = []
        if header:
            out.append(PlannedMessage(header, 0))
        for text, count in _pack_tokens(tokens, TEXT_LIMIT):
            out.append(PlannedMessage(text, count))
        return out
    if header and tokens:
        return [PlannedMessage(text, count) for text, count in _pack_tokens(tokens, TEXT_LIMIT, prefix=header)]
    if header:
        return [PlannedMessage(header, 0)]
    return [PlannedMessage(text, count) for text, count in _pack_tokens(tokens, TEXT_LIMIT)]


def build_plan(
    header: str, tokens: list[str], media: MediaRef | None, layout: str, media_enabled: bool
) -> list[PlannedMessage]:
    """План отправки. Медиа с caption (фото/видео/gif/голос/аудио/документ)
    прикрепляется к первому сообщению с упоминаниями, если всё помещается в
    1024 символа. Стикер и кружок caption не поддерживают — отдельное медиа
    и отдельное сообщение с призывом."""
    layout = layout if layout in TEMPLATE_LAYOUTS else "inline"
    if media is not None and media_enabled:
        if media.kind in CAPTION_KINDS:
            caption_fits = len(header) <= CAPTION_LIMIT
            if layout == "inline" and caption_fits:
                if not tokens:
                    return [PlannedMessage(header, 0, media.kind, media.file_id, True)]
                chunks = _pack_tokens(tokens, CAPTION_LIMIT, prefix=header)
                first_text, first_n = chunks[0]
                if first_n > 0:
                    out = [PlannedMessage(first_text, first_n, media.kind, media.file_id, True)]
                    rest = tokens[first_n:]
                    if rest:
                        out.extend(PlannedMessage(t, n) for t, n in _pack_tokens(rest, TEXT_LIMIT))
                    return out
            # Заголовок отдельной подписью к медиа, упоминания — следующим сообщением.
            if caption_fits and (layout == "separate" or tokens):
                out = [PlannedMessage(header, 0, media.kind, media.file_id, True)]
                if tokens:
                    out.extend(PlannedMessage(t, n) for t, n in _pack_tokens(tokens, TEXT_LIMIT))
                return out
            # Заголовок не влез в caption: медиа без подписи + обычный текстовый план.
            return [PlannedMessage("", 0, media.kind, media.file_id, False)] + _text_plan(header, tokens, layout)
        # Стикер / кружок: Bot API не принимает caption — медиа отдельно.
        return [PlannedMessage("", 0, media.kind, media.file_id, False)] + _text_plan(header, tokens, layout)
    return _text_plan(header, tokens, layout)


class SummonBusy(RuntimeError):
    """Другой призыв уже отправляется в этот чат."""


class MentionService:
    def __init__(self, repo) -> None:
        self.repo = repo
        self._runs: dict[int, tuple[int, asyncio.Event]] = {}
        self._locks: dict[int, asyncio.Lock] = {}
        self._sleep = asyncio.sleep

    def _lock(self, chat_id: int) -> asyncio.Lock:
        lock = self._locks.get(chat_id)
        if lock is None:
            if len(self._locks) > 10_000:
                # Не держать бесконечно много замков; активные всё равно останутся у задач.
                self._locks.clear()
            lock = self._locks[chat_id] = asyncio.Lock()
        return lock

    # ---------- сбор участников ----------
    async def _admins(self, gw, chat_id: int) -> list:
        fn = getattr(gw, "list_admins", None)
        if fn is None:
            return []
        try:
            return list(await fn(chat_id))
        except Exception:  # noqa: BLE001 — недоступный список админов не срывает призыв
            log.info("list_admins %s не получен", chat_id)
            return []

    async def _member_count(self, gw, chat_id: int) -> int | None:
        fn = getattr(gw, "get_member_count", None)
        if fn is None:
            return None
        try:
            value = await fn(chat_id)
            return int(value) if value is not None else None
        except Exception:  # noqa: BLE001 — честно покажем «неизвестно»
            return None

    async def member_count(self, gw, chat_id: int) -> int | None:
        """Публичная обёртка для панели: всего участников в группе (или None)."""
        return await self._member_count(gw, chat_id)

    async def collect(self, gw, group: Group, actor_id: int) -> tuple[list[MemberCandidate], int, int | None]:
        chat_id = group.chat_id
        now = self.repo.now()
        category = group.mention_category if group.mention_category in ("active", "all") else "active"
        days = max(1, int(group.mention_window_days or 30))
        since = None if category == "all" else now - days * 86400
        rows = await self.repo.mention_members(chat_id, since)
        admins = await self._admins(gw, chat_id)

        admin_ids = {a.user_id for a in admins if not a.is_bot}
        bot_ids = {a.user_id for a in admins if a.is_bot}
        try:
            for staff in await self.repo.list_ranks(chat_id):
                if staff.rank >= 2:  # администратор и выше в боте
                    admin_ids.add(staff.user_id)
        except Exception as exc:  # noqa: BLE001
            log.warning("event=secondary_operation_failed error_code=%s", type(exc).__name__)

        if category == "all":
            known_ids = {uid for uid, *_ in rows}
            for a in admins:
                if a.user_id not in known_ids:
                    rows.append((a.user_id, a.name, (a.username or "").lower() or None, a.is_bot, 0))

        exclude: set[int] = set()
        if group.mention_exclude_admins:
            exclude |= admin_ids
        if group.mention_exclude_bots:
            exclude |= bot_ids
        if group.mention_exclude_blacklist:
            exclude |= await self.repo.mention_exclusion_ids(chat_id)
            try:
                exclude |= {b.user_id for b in await self.repo.active_bans(chat_id)}
            except Exception:  # noqa: BLE001
                log.info("active_bans %s не получен", chat_id)
        if group.mention_respect_optout:
            exclude |= await self.repo.mention_optout_ids(chat_id)

        limit = max(0, int(group.mention_max_people or 0))
        out: list[MemberCandidate] = []
        seen: set[int] = set()
        for uid, name, uname, is_bot, last_seen in rows:
            if uid == actor_id or uid in seen or uid in exclude:
                continue
            if group.mention_exclude_bots and (is_bot or uid in bot_ids):
                continue
            seen.add(uid)
            out.append(MemberCandidate(uid, name or f"ID {uid}", uname, bool(is_bot), int(last_seen)))
            if limit and len(out) >= limit:
                break
        known = await self.repo.count_group_members(chat_id)
        total = await self._member_count(gw, chat_id)
        return out, known, total

    # ---------- отправка с повтором ----------
    async def _send_text(self, gw, chat_id: int, text: str) -> tuple[int | None, bool]:
        attempts = 0
        while True:
            attempts += 1
            try:
                mid = await gw.send_message(chat_id, text)
                if mid is None:
                    return None, True
                return mid, False
            except TelegramRetryAfter as e:
                wait = max(1, min(int(e.retry_after), MAX_WAIT))
                log.warning("Призыв %s: FloodWait %ss (попытка %s)", chat_id, wait, attempts)
                if attempts >= MAX_RETRIES or int(e.retry_after) > MAX_WAIT:
                    return None, True
                await self._sleep(wait)
            except TelegramNetworkError as e:
                log.warning("Призыв %s: сеть (%s)", chat_id, e)
                if attempts >= 2:
                    return None, True
                await self._sleep(1)
            except Exception as e:  # noqa: BLE001 — один сбой не должен ронять обработчик
                log.warning("Призыв %s: ошибка отправки текста: %s", chat_id, e)
                return None, True

    async def _send_media(
        self, gw, chat_id: int, kind: str, file_id: str, caption: str | None
    ) -> tuple[int | None, bool]:
        fn = getattr(gw, "send_media", None)
        if fn is None:
            return None, True
        attempts = 0
        while True:
            attempts += 1
            try:
                mid = await fn(chat_id, kind, file_id, caption)
                if mid is None:
                    return None, True
                return mid, False
            except TelegramRetryAfter as e:
                wait = max(1, min(int(e.retry_after), MAX_WAIT))
                log.warning("Призыв %s: FloodWait %ss на медиа (попытка %s)", chat_id, wait, attempts)
                if attempts >= MAX_RETRIES or int(e.retry_after) > MAX_WAIT:
                    return None, True
                await self._sleep(wait)
            except TelegramNetworkError as e:
                log.warning("Призыв %s: сеть на медиа (%s)", chat_id, e)
                if attempts >= 2:
                    return None, True
                await self._sleep(1)
            except Exception as e:  # noqa: BLE001
                log.warning("Призыв %s: ошибка отправки медиа: %s", chat_id, e)
                return None, True

    def initiator(self, gid: int) -> int | None:
        current = self._runs.get(gid)
        return current[0] if current else None

    def stop(self, gid: int) -> bool:
        current = self._runs.get(gid)
        if current:
            current[1].set()
        return current is not None

    async def summon(self, gw, group: Group, actor_id: int, actor_html: str, **options) -> SummonResult:
        gid = group.chat_id
        if gid in self._runs:
            raise SummonBusy
        stopped = asyncio.Event()
        self._runs[gid] = (actor_id, stopped)
        try:
            return await self._send_plan(gw, group, actor_id, actor_html, stopped=stopped, **options)
        finally:
            self._runs.pop(gid, None)

    async def _send_plan(
        self,
        gw,
        group: Group,
        actor_id: int,
        actor_html: str,
        *,
        stopped: asyncio.Event,
        template: MentionTemplate | None = None,
        extra: str = "",
        media: MediaRef | None = None,
    ) -> SummonResult:
        """Собрать участников, разбить на сообщения, отправить и вернуть статистику."""
        members, known, total = await self.collect(gw, group, actor_id)
        result = SummonResult(found=len(members), coverage_known=known, coverage_total=total)
        if not members:
            return result

        if template is not None:
            header_spec = HeaderSpec(
                actor_html=actor_html,
                title=template.title,
                body=template.body,
                emoji=template.emoji,
                style=template.style,
                extra=extra,
                template_name=template.name,
            )
            mode = template.mention_mode or "auto"
            layout = template.layout or "inline"
            if media is None and template.media_kind and template.media_file_id:
                media = MediaRef(template.media_kind, template.media_file_id)
        else:
            header_spec = HeaderSpec(actor_html=actor_html, extra=extra)
            mode, layout = "auto", "inline"
        header = render_header(header_spec)
        tokens = [render_mention(m, mode) for m in members]
        plan = build_plan(header, tokens, media, layout, bool(group.mention_media_enabled))
        result.planned = len(plan)

        interval = max(0, min(60, int(group.mention_interval or 0)))
        async with self._lock(group.chat_id):
            consecutive_errors = 0
            for idx, pm in enumerate(plan):
                if stopped.is_set():
                    break
                if consecutive_errors >= 3:
                    result.errors += len(plan) - idx
                    break
                failed = False
                if pm.media_kind and pm.media_file_id:
                    mid, err = await self._send_media(
                        gw, group.chat_id, pm.media_kind, pm.media_file_id, pm.text or None
                    )
                    if not err and mid is not None:
                        result.messages += 1
                        result.sent += pm.mentions
                    else:
                        failed = True
                        result.errors += 1
                        # Медиа не ушло, но подпись (с упоминаниями) можно отправить текстом.
                        if pm.caption_fallback and pm.text:
                            mid2, err2 = await self._send_text(gw, group.chat_id, pm.text)
                            if not err2 and mid2 is not None:
                                result.messages += 1
                                result.sent += pm.mentions
                                failed = False
                else:
                    mid, err = await self._send_text(gw, group.chat_id, pm.text)
                    if not err and mid is not None:
                        result.messages += 1
                        result.sent += pm.mentions
                    else:
                        failed = True
                        result.errors += 1
                consecutive_errors = consecutive_errors + 1 if failed else 0
                if interval and idx + 1 < len(plan):
                    await self._sleep(interval)
        return result
