"""Группа: команды модерации (мут, бан, кик, варны, ранги, жалобы),
подсказки «мут?» и антиреклама (сообщения ботов).

Кто что может — services/ranks.py. Команда без префикса от участника без
ранга — обычное сообщение (его проверит защита группы)."""

from __future__ import annotations

import logging
import secrets

from aiogram import F, Router
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.filters import Filter
from aiogram.types import CallbackQuery, Message, TelegramObject, User

from .. import help_docs, texts
from .. import keyboards as kb
from ..context import AppContext
from ..rich import mention
from ..services import ads
from ..services.adconfig import SUSPICIOUS
from ..services.content import media_info, message_text
from ..services.guard import Incoming
from ..services.moderation import (
    BAN_DEFAULT,
    BOT_RIGHT,
    FOREVER,
    MUTE_DEFAULT,
    PUNISHING,
    STEP_DOWN,
    WARN_DEFAULT,
    WARN_MAX,
    WARN_MIN,
    ModCommand,
    clamp_duration,
    format_duration,
    parse,
)
from ..services.ranks import MODERATOR_MAX_MUTE, TITLES, Rank, can_act_on, can_assign, parse_rank
from ..services.reports import MAX_RECIPIENTS, Report, message_link
from .common import is_developer, owns_group

log = logging.getLogger(__name__)
router = Router(name="moderation")
router.message.filter(F.chat.type.in_({"group", "supergroup"}))
router.edited_message.filter(F.chat.type.in_({"group", "supergroup"}))

DEFAULT_WARN_LIMIT = 3
DEFAULT_WARN_MUTE = 1440  # минут


# ---------- антиреклама (сообщения ботов) ----------
async def bot_ads(handler, event: TelegramObject, data):
    """До команд. Не передаём ботов в обработчики наказаний даже при ошибке."""
    if not isinstance(event, Message):
        return await handler(event, data)
    app = data.get("app")
    if (
        app is None
        or not event.from_user
        or not ads.is_bot_message(event, app.gw.bot_id)
        or not (event.text or event.caption or event.reply_markup)
    ):
        return await handler(event, data)
    gid = event.chat.id
    try:
        uid = data["event_update"].update_id
        if app.ads.seen.get(uid):
            return
        app.ads.seen.set(uid, True, 3600)
        group = await app.repo.get_group(gid)
        if not group or not owns_group(app, group):
            return
        if not group.ads_enabled:
            app.ads.record(event, "фильтр выключен")
            return
        sender = event.from_user.id
        if str(sender) in group.ads_allow.split() or await app.repo.is_trusted(gid, sender):
            app.ads.record(event, "бот в исключениях")
            return
        try:
            result = await app.ads.check(event, group)
        except Exception:
            app.ads.record(event, "ошибка анализа")
            raise
        outcome = result.keep_reason or "наблюдение"
        success = False
        if result.action == "delete":
            try:
                success = await app.gw.delete_message(gid, event.message_id)
            except Exception:
                app.ads.record(event, f"{result.score}/100 · ошибка удаления")
                raise
            outcome = "удалено" if success else "Telegram отклонил удаление"
            if not success:
                log.warning("Антиреклама: не удалось удалить %s/%s", gid, event.message_id)
        app.ads.record(event, f"{result.score}/100 · {outcome}")
        if group.ads_observe or result.suspicious or result.score >= SUSPICIOUS:
            log.info("Антиреклама %s/%s %s score=%s %s", gid, event.message_id, outcome, result.score, result.reasons)
        if success:
            await app.repo.record_ad_deletion(gid)
            if result.targets:
                await app.repo.add_ad_marks(gid, sender, result.targets)
            if group.log_chat_id and group.log_chat_id != gid:
                await app.journal.write(
                    gid,
                    f"Удалена реклама бота <code>{sender}</code> · сообщение №{event.message_id}",
                    kb.not_ad(gid, sender),
                )
        elif result.suspicious and group.log_chat_id and group.log_chat_id != gid:
            await app.journal.write(gid, f"Антиреклама · подозрительно. Сообщение №{event.message_id} оставлено.")
    except Exception as exc:  # noqa: BLE001 — отказ классификатора всегда оставляет сообщение
        log.warning("Антиреклама %s/%s: %s", gid, event.message_id, type(exc).__name__)


@router.edited_message()
async def edited_message(message: Message, app: AppContext) -> None:
    """Бот может дописать рекламу в уже отправленное сообщение, человек — мат или 18+."""
    if not owns_group(app, await app.repo.get_group(message.chat.id)):
        return
    user = message.from_user
    if message.sender_chat is not None or user is None or user.is_bot:
        return
    media = media_info(message)
    await app.guard.check_edit(
        Incoming(
            group_id=message.chat.id,
            group_title=message.chat.title or "",
            user_id=user.id,
            user_name=user.full_name or user.username or texts.USER_FALLBACK,
            message_id=message.message_id,
            text=message_text(message),
            sticker_set=message.sticker.set_name if message.sticker else None,
            file_id=media[0] if media else None,
            file_unique_id=media[1] if media else None,
            media_kind=media[2] if media else None,
            media_mime=media[3] if media else "image/jpeg",
            media_duration=media[4] if media else None,
        )
    )


# ---------- общее ----------
class ModCommandFilter(Filter):
    async def __call__(self, message: Message, app: AppContext) -> bool | dict:
        if message.from_user is None or message.from_user.is_bot:
            return False
        cmd = parse(message.text, app.bot_username)
        return {"cmd": cmd} if cmd else False


INFO_DELAY = 60  # подтверждение амнистии ждёт нажатия минуту
ERROR_DELAY = 20  # «кому?», «не хватает ранга» и т.п.


async def _tell(app: AppContext, message: Message, text: str, *, info: bool = False) -> None:
    """Ответ на команду виден всей группе. Подсказки и списки остаются;
    ошибки («кому?», «не хватает ранга») исчезают через 20 с. Команду
    человека бот не трогает."""
    actor = message.from_user
    if info:
        await app.gw.send_message(message.chat.id, text)
        return
    if actor is not None:
        if "А" <= text[:1] <= "Я" or text[:1] == "Ё":
            text = text[0].lower() + text[1:]
        text = f"{mention(actor.id, _name(actor))}, {text}"
    await app.tidy.transient(message.chat.id, text, delay=ERROR_DELAY)


async def _whisper(app: AppContext, message: Message, text: str) -> None:
    """Видит только автор (жалобы — чтобы не выдать, кто пожаловался)."""
    if message.from_user and await app.gw.send_ephemeral(message.chat.id, message.from_user.id, text):
        return
    await app.tidy.transient(message.chat.id, text, delay=10)


def _name(user: User) -> str:
    return user.full_name or (f"@{user.username}" if user.username else str(user.id))


def _known_name(name: str) -> str | None:
    """«ID 123» — имя неизвестно, в банлист не пишем."""
    return None if name.startswith("ID ") else name


def _real_reply(message: Message) -> Message | None:
    """В темах форума Telegram подставляет «ответ» на служебное сообщение
    о создании темы — это не ответ человеку."""
    reply = message.reply_to_message
    if reply is None or reply.forum_topic_created is not None:
        return None
    return reply


async def _resolve_target(app: AppContext, message: Message, cmd: ModCommand) -> tuple[int, str] | str | None:
    """(id, имя) цели, текст ошибки или None — цель не указана."""
    reply = _real_reply(message)
    explicit = {e.user.id for e in message.entities or () if e.type == "text_mention" and e.user}
    if cmd.user_id:
        explicit.add(cmd.user_id)
    if cmd.username:
        known = await app.repo.user_by_username(cmd.username)
        if known is None:
            return texts.MOD_UNKNOWN_USER
        explicit.add(known)
    if reply and reply.from_user and not reply.sender_chat:
        explicit.add(reply.from_user.id)
    if len(explicit) > 1:
        return "Ответ и указанный участник не совпадают. Выберите одного участника."
    if cmd.user_id:
        return cmd.user_id, f"ID {cmd.user_id}"
    if cmd.username:
        return next(iter(explicit)), f"@{cmd.username}"
    for e in message.entities or []:
        if e.type == "text_mention" and e.user:
            return e.user.id, _name(e.user)
    if reply is not None and reply.from_user is not None and reply.sender_chat is None:
        return reply.from_user.id, _name(reply.from_user)
    return None


async def _bot_allowed(app: AppContext, chat_id: int, right: str | None) -> str | None:
    info = await app.perms.bot_rights(chat_id)
    if right == "restrict" and not (info and info.can_restrict_members):
        return texts.mod_bot_rights("«Блокировка участников»")
    if right == "delete" and not (info and info.can_delete_messages):
        return texts.mod_bot_rights("«Удаление сообщений»")
    return None


async def _protected(app: AppContext, chat_id: int, action: str, actor_rank: Rank, target_id: int) -> str | None:
    """Можно ли наказать цель: не бот, ранг ниже, не администратор Telegram."""
    if target_id == app.gw.bot_id:
        return texts.mod_target_bot(action)
    if not can_act_on(actor_rank, await app.ranks.of(chat_id, target_id, fresh=True)):
        return texts.mod_target_higher(action)
    info = await app.perms.member(chat_id, target_id, fresh=True)
    if info is not None and info.is_admin:
        return texts.mod_target_admin(action)  # Telegram не даёт ограничивать администраторов
    return None


async def _journal(app: AppContext, message: Message, kind: str, target: tuple[int, str] | None, *lines: str) -> None:
    if message.from_user is None:
        return
    actor = message.from_user
    entry = [f"{texts.JOURNAL_ACTOR}{mention(actor.id, _name(actor))}"]
    if target:
        entry.append(f"{texts.JOURNAL_TARGET}{mention(target[0], target[1])} (ID <code>{target[0]}</code>)")
    await app.journal.write(message.chat.id, texts.log_entry(kind, message.chat.title or "", [*entry, *lines]))


# Что владелец бота может сделать сам себе прямо в группе (мут и бан — из лички: /me).
SELF_ACTIONS = frozenset({"unwarn", "promote", "demote", "trust", "untrust", "unmute", "unban"})


# ---------- команды ----------
@router.message(ModCommandFilter())
async def moderation(message: Message, app: AppContext, cmd: ModCommand, *, delegated_rank: Rank | None = None) -> None:
    if message.from_user is None:
        return
    chat_id = message.chat.id
    if not owns_group(app, await app.repo.get_group(chat_id)):
        return
    if message.sender_chat is not None:
        if message.sender_chat.id == chat_id and cmd.explicit:
            await app.tidy.transient(chat_id, texts.ANONYMOUS_ADMIN, delay=15)
            return
        raise SkipHandler()
    actor = message.from_user
    rank = delegated_rank if delegated_rank is not None else await app.ranks.of(chat_id, actor.id, fresh=True)
    action = cmd.action

    if cmd.hint:
        section = help_docs.BY_ACTION[action]
        await _tell(
            app,
            message,
            texts.cmd_hint(section, action, TITLES[rank], rank >= await app.ranks.required(chat_id, action)),
            info=True,
        )
        if rank == Rank.NONE:
            raise SkipHandler()  # дальше — обычная проверка сообщения
        return
    if cmd.error:
        await _tell(app, message, cmd.error)
        return
    if not cmd.explicit and cmd.reason.casefold().startswith(("это ", "какой-то ", "какая-то ", "слишком ")):
        raise SkipHandler()
    if action == "report":
        await _report(app, message, cmd)
        return
    if action == "rank" and len(cmd.reason.split()) <= 2 and "?" not in cmd.reason and parse_rank(cmd.reason):
        # «ранг модератор» ответом — назначение, а не вопрос «какой у него ранг»
        cmd.action = action = "promote"
        cmd.rank_text, cmd.reason = cmd.reason, ""
    if action in ("staff", "rank", "warns"):
        await _info(app, message, cmd, rank)
        if rank == Rank.NONE:
            raise SkipHandler()
        return
    if action in SELF_ACTIONS and rank < Rank.OWNER and not app.panel_owner_id and is_developer(app, actor.id):
        # Владелец бота сам себе: снять варн, поменять ранг, доверие — без проверки ранга.
        own = await _resolve_target(app, message, cmd)
        if isinstance(own, tuple) and own[0] == actor.id:
            rank = Rank.OWNER
    if rank == Rank.NONE:
        if (
            action in ("promote", "demote")
            and (cmd.explicit or not cmd.rank_text or parse_rank(cmd.rank_text))
            and (message.reply_to_message or cmd.username or cmd.user_id)
        ):
            await _tell(app, message, texts.mod_rank_low(TITLES[await app.ranks.required(chat_id, action)]))
        raise SkipHandler()  # не модератор — обычное сообщение

    if action in ("banlist", "mutelist", "warnlist", "amnesty"):
        if (cmd.reason or cmd.username or cmd.user_id) and not cmd.explicit:
            raise SkipHandler()  # «баны тут редкость» — обычная речь
        if rank < await app.ranks.required(chat_id, action):
            await _tell(app, message, texts.mod_rank_low(TITLES[await app.ranks.required(chat_id, action)]))
        elif action == "amnesty":
            await _amnesty_ask(app, message)
        else:
            await app.gw.send_message(chat_id, *await _list_page(app, chat_id, action, actor.id, 0))
        return

    if action == "del":
        if rank < await app.ranks.required(chat_id, action):
            await _tell(app, message, texts.mod_rank_low(TITLES[await app.ranks.required(chat_id, action)]))
            return
        await _delete(app, message, cmd)
        return

    target = await _resolve_target(app, message, cmd)
    if target is None:
        if cmd.explicit:
            await _tell(app, message, texts.MOD_NO_TARGET)
            return
        raise SkipHandler()  # «мут» без адресата — просто слово в разговоре
    if isinstance(target, str):
        await _tell(app, message, target)
        return
    if cmd.rank_text and parse_rank(cmd.rank_text) is None and not cmd.explicit:
        raise SkipHandler()  # «повысить зарплату» в разговоре
    if rank < await app.ranks.required(chat_id, action):
        await _tell(app, message, texts.mod_rank_low(TITLES[await app.ranks.required(chat_id, action)]))
        return
    if action in ("promote", "demote"):
        await _set_rank(app, message, cmd, rank, target)
        return
    if action == "add":
        await _add_back(app, message, rank, target)
        return

    await apply_action(app, message, cmd, rank, target)


async def apply_action(app: AppContext, message: Message, cmd: ModCommand, rank: Rank, target: tuple[int, str]):
    """Общий путь для команды и подтверждённого действия из карточки."""
    actor = message.from_user
    chat_id = message.chat.id
    action = cmd.action
    if not actor or rank == Rank.NONE or rank < await app.ranks.required(chat_id, action):
        return
    target_id, target_name = target
    if action in PUNISHING:
        problem = await _protected(app, chat_id, action, rank, target_id)
        if problem:
            await _tell(app, message, problem)
            return
    problem = await _bot_allowed(app, chat_id, BOT_RIGHT.get(action))
    if problem:
        await _tell(app, message, problem)
        return
    if action == "warn":
        await _warn(app, message, cmd, target)
        return
    if action == "unwarn":
        await _unwarn(app, message, target)
        return

    who = mention(target_id, target_name)
    now = app.repo.now()
    if action in ("mute", "ban") and cmd.duration and not 40 <= cmd.duration <= 366 * 86400:
        await _tell(app, message, "Укажите от 40 секунд до 366 дней. Для короткого срока нужен запас на доставку.")
        return
    duration = ""
    ok = True
    if action == "mute":
        seconds = clamp_duration(cmd.duration if cmd.duration is not None else MUTE_DEFAULT)
        if rank == Rank.MODERATOR and (seconds == FOREVER or seconds > MODERATOR_MAX_MUTE):
            await _tell(app, message, texts.MOD_MODERATOR_LIMIT)
            return
        ok = await app.gw.restrict(chat_id, target_id, now + seconds if seconds else 0)
        duration = format_duration(seconds)
        if ok:
            await app.repo.add_punishment(chat_id, target_id, "mod_mute", cmd.reason, seconds or None)
            await app.repo.add_mute(
                chat_id, target_id, _known_name(target_name), now + seconds if seconds else 0, cmd.reason, actor.id
            )
    elif action == "unmute":
        ok = await app.gw.unrestrict(chat_id, target_id)
        if ok:
            await app.repo.remove_mute(chat_id, target_id)
            app.flood.reset(chat_id, target_id)
            await app.repo.set_flood_state(chat_id, target_id, "normal")
    elif action == "ban":
        seconds = clamp_duration(cmd.duration if cmd.duration is not None else BAN_DEFAULT)
        ok = await app.gw.ban(chat_id, target_id, now + seconds if seconds else 0)
        duration = format_duration(seconds)
        if ok:
            await app.repo.add_punishment(chat_id, target_id, "mod_ban", cmd.reason, seconds or None)
            await app.repo.add_ban(
                chat_id, target_id, _known_name(target_name), now + seconds if seconds else 0, cmd.reason, actor.id
            )
    elif action == "unban":
        ok = await app.gw.unban(chat_id, target_id)
        if ok:
            await app.repo.remove_ban(chat_id, target_id)
    elif action == "kick":
        ok = await app.gw.ban(chat_id, target_id) and await app.gw.unban(chat_id, target_id)
        if ok:
            await app.repo.add_punishment(chat_id, target_id, "mod_kick", cmd.reason)
    elif action == "trust":
        await app.repo.add_trusted(chat_id, target_id, actor.id)
    elif action == "untrust":
        await app.repo.remove_trusted(chat_id, target_id)

    if not ok:
        await _tell(app, message, texts.MOD_FAILED)
        return
    log.info("Модерация %s: %s -> %s в %s", action, actor.id, target_id, chat_id)
    await app.gw.send_message(chat_id, texts.mod_done(action, who, duration, cmd.reason))
    await _journal(
        app,
        message,
        action,
        target,
        f"{texts.JOURNAL_TERM}{duration}" if duration else "",
        f"{texts.JOURNAL_REASON}{cmd.reason}" if cmd.reason else "",
    )


async def _delete(app: AppContext, message: Message, cmd: ModCommand) -> None:
    chat_id = message.chat.id
    reply = _real_reply(message)
    if reply is None:
        if cmd.explicit:
            await _tell(app, message, texts.MOD_NO_REPLY)
            return
        raise SkipHandler()
    problem = await _bot_allowed(app, chat_id, "delete")
    if problem:
        await _tell(app, message, problem)
        return
    await app.gw.delete_message(chat_id, reply.message_id)
    await app.gw.delete_message(chat_id, message.message_id)
    author = reply.from_user
    await _journal(app, message, "del", (author.id, _name(author)) if author else None)


# ---------- предупреждения ----------
async def _warn_settings(app: AppContext, chat_id: int) -> tuple[int, int]:
    group = await app.repo.get_group(chat_id)
    if group is None:
        return DEFAULT_WARN_LIMIT, DEFAULT_WARN_MUTE
    return group.warn_limit, group.warn_mute_minutes


async def _warn(app: AppContext, message: Message, cmd: ModCommand, target: tuple[int, str]) -> None:
    if message.from_user is None:
        return
    chat_id = message.chat.id
    target_id, target_name = target
    who = mention(target_id, target_name)
    limit, minutes = await _warn_settings(app, chat_id)
    punishment = texts.punishment_label(minutes)
    now = app.repo.now()
    custom = cmd.duration is not None
    seconds = (
        WARN_DEFAULT
        if cmd.duration is None
        else (WARN_MAX if cmd.duration == 0 else min(max(cmd.duration, WARN_MIN), WARN_MAX))
    )
    await app.repo.add_warn(chat_id, target_id, message.from_user.id, cmd.reason, _known_name(target_name), seconds)
    count = len(await app.repo.active_warns(chat_id, target_id, now))
    term = format_duration(seconds) if custom else ""
    if count < limit:
        await app.gw.send_message(chat_id, texts.warn_done(who, count, limit, punishment, cmd.reason, term))
        await _journal(
            app,
            message,
            "warn",
            target,
            f"{texts.WARN_PUNISHED} {count}/{limit}" + (f" {term}" if term else ""),
            f"{texts.JOURNAL_REASON}{cmd.reason}" if cmd.reason else "",
        )
        return
    if minutes == 0:
        ok = await app.gw.ban(chat_id, target_id, 0)
        kind = "mod_ban"
    else:
        ok = await app.gw.restrict(chat_id, target_id, now + minutes * 60)
        kind = "mod_mute"
    if not ok:
        await _tell(app, message, texts.MOD_FAILED)
        return
    await app.repo.clear_warns(chat_id, target_id)
    why = f"{texts.WARN_REASON_LIMIT} ({cmd.reason})" if cmd.reason else texts.WARN_REASON_LIMIT
    await app.repo.add_punishment(chat_id, target_id, kind, why, minutes * 60 or None)
    if kind == "mod_ban":
        await app.repo.add_ban(chat_id, target_id, _known_name(target_name), 0, why, message.from_user.id)
    else:
        await app.repo.add_mute(
            chat_id, target_id, _known_name(target_name), now + minutes * 60, why, message.from_user.id
        )
    await app.gw.send_message(chat_id, texts.warn_limit_hit(who, limit, minutes, cmd.reason))
    await _journal(
        app,
        message,
        "warn_limit",
        target,
        f"{limit}/{limit} предупреждений → {punishment}",
        f"{texts.JOURNAL_REASON}{cmd.reason}" if cmd.reason else "",
    )


async def _unwarn(app: AppContext, message: Message, target: tuple[int, str]) -> None:
    chat_id = message.chat.id
    target_id, target_name = target
    now = app.repo.now()
    if not await app.repo.remove_last_warn(chat_id, target_id, now):
        await _tell(app, message, texts.UNWARN_NONE)
        return
    limit, _ = await _warn_settings(app, chat_id)
    left = len(await app.repo.active_warns(chat_id, target_id, now))
    await app.gw.send_message(chat_id, texts.unwarn_done(mention(target_id, target_name), left, limit))
    await _journal(app, message, "unwarn", target, f"{texts.JOURNAL_LEFT}{left}/{limit}")


# ---------- ранги ----------
def _assignable(rank: Rank) -> str:
    return ", ".join(
        TITLES[r].lower() for r in (Rank.MODERATOR, Rank.ADMIN, Rank.HEAD, Rank.DEPUTY) if can_assign(rank, r)
    )


async def _set_rank(app: AppContext, message: Message, cmd: ModCommand, rank: Rank, target: tuple[int, str]) -> None:
    if message.from_user is None:
        return
    chat_id = message.chat.id
    target_id, target_name = target
    if target_id == app.gw.bot_id:
        await _tell(app, message, texts.mod_target_bot(cmd.action))
        return
    target_rank = await app.ranks.of(chat_id, target_id, fresh=True)
    if target_rank >= Rank.OWNER:
        await _tell(app, message, texts.MOD_OWNER_FIXED)
        return
    if not can_act_on(rank, target_rank):
        await _tell(app, message, texts.mod_target_higher(cmd.action))
        return
    who = mention(target_id, target_name)
    if cmd.action == "promote":
        if cmd.rank_text:
            new = parse_rank(cmd.rank_text)
        else:  # «повысить» без ранга — на ступень выше
            new = Rank.MODERATOR if target_rank < Rank.MODERATOR else Rank(target_rank + 1)
            if new > Rank.DEPUTY:
                await _tell(app, message, texts.MOD_RANK_TOP)
                return
        if new is None:
            await _tell(app, message, texts.MOD_RANK_USAGE)
            return
        if not can_assign(rank, new):
            await _tell(app, message, texts.mod_cant_assign(_assignable(rank)))
            return
        await app.repo.set_rank(chat_id, target_id, new, message.from_user.id, name=target_name)
        await app.gw.send_message(chat_id, texts.mod_done("promote", who, extra=TITLES[new].lower()))
        await _journal(app, message, "promote", target, f"{texts.JOURNAL_RANK}{TITLES[target_rank]} → {TITLES[new]}")
    else:
        if target_rank == Rank.NONE:
            await _tell(app, message, texts.UNKNOWN_RANK)
            return
        if cmd.word in STEP_DOWN:  # «понизить» — на ступень или до указанного ранга
            lower = parse_rank(cmd.rank_text) if cmd.rank_text else Rank(target_rank - 1)
            if lower is None:
                await _tell(app, message, texts.MOD_RANK_USAGE)
                return
            if lower >= target_rank:
                await _tell(app, message, texts.MOD_NOT_LOWER)
                return
            if lower > Rank.NONE:
                await app.repo.set_rank(chat_id, target_id, lower, message.from_user.id, name=target_name)
                await app.gw.send_message(chat_id, texts.mod_done("lower", who, extra=TITLES[lower].lower()))
                await _journal(
                    app, message, "demote", target, f"{texts.JOURNAL_RANK}{TITLES[target_rank]} → {TITLES[lower]}"
                )
                log.info("Ранг понижен: %s -> %s в %s", message.from_user.id, target_id, chat_id)
                return
        await app.repo.set_rank(chat_id, target_id, Rank.NONE, message.from_user.id, name=target_name)
        await app.gw.send_message(chat_id, texts.mod_done("demote", who))
        await _journal(
            app, message, "demote", target, f"{texts.JOURNAL_RANK}{TITLES[target_rank]} → {texts.JOURNAL_RANK_NONE}"
        )
    log.info("Ранг %s: %s -> %s в %s", cmd.action, message.from_user.id, target_id, chat_id)


# ---------- справочные: состав, ранг, варны ----------
async def _info(app: AppContext, message: Message, cmd: ModCommand, rank: Rank) -> None:
    if message.from_user is None:
        return
    chat_id = message.chat.id
    if cmd.action == "staff":
        if cmd.reason and not cmd.explicit:
            raise SkipHandler()  # «админы, помогите» — обычная речь
        await _tell(app, message, texts.staff_list(await app.ranks.staff(chat_id), TITLES), info=True)
        return
    target = await _resolve_target(app, message, cmd)
    if isinstance(target, str):
        await _tell(app, message, target)
        return
    if target is None and cmd.reason and not cmd.explicit:
        raise SkipHandler()  # «ранг у него высокий»
    if cmd.action == "rank":
        uid, name = target or (message.from_user.id, _name(message.from_user))
        their = await app.ranks.of(chat_id, uid, fresh=True)
        await _tell(
            app, message, texts.rank_info(mention(uid, name), TITLES[their], texts.RANK_CAN[int(their)]), info=True
        )
        return
    # варны: свои — всем, чужие — модераторам
    if target is None or rank < Rank.MODERATOR:
        target = (message.from_user.id, _name(message.from_user))
    limit, _ = await _warn_settings(app, chat_id)
    now = app.repo.now()
    warns = await app.repo.active_warns(chat_id, target[0], now)
    await _tell(app, message, texts.warns_list(mention(*target), warns, limit, now), info=True)


# ---------- списки ----------
async def _list_page(app: AppContext, chat_id: int, action: str, actor: int, page: int):
    from collections.abc import Callable

    rows: list
    render: Callable[..., str]
    now = app.repo.now()
    if action == "banlist":
        rows = await app.repo.active_bans(chat_id)
        render, value = texts.banlist, now
    elif action == "mutelist":
        rows = await app.repo.active_mutes(chat_id)
        render, value = texts.mutelist, now
    else:
        rows = await app.repo.warned_members(chat_id, now)
        value, _ = await _warn_settings(app, chat_id)
        render = texts.warnlist
    size = 8
    pages = (len(rows) + size - 1) // size
    if pages <= 1:
        return render(rows, value), None
    page = min(page, pages - 1)
    text = render(rows[page * size : (page + 1) * size], value)
    buttons = [
        kb._btn(label, callback_data=f"lst:{actor}:{action}:{i}")
        for label, i in (("‹", page - 1), ("›", page + 1))
        if 0 <= i < pages
    ]
    return text + f"\nСтраница {page + 1}/{pages} · всего {len(rows)}", kb._kb([buttons])


@router.callback_query(F.data.regexp(r"^lst:[0-9]{1,19}:(banlist|mutelist|warnlist):[0-9]{1,8}$"))
async def list_page(cb: CallbackQuery, app: AppContext):
    if not cb.data or not cb.message or cb.message.chat.type not in ("group", "supergroup"):
        await cb.answer("Откройте список в группе.")
        return
    _, actor, action, page = cb.data.split(":")
    gid = cb.message.chat.id
    group = await app.repo.get_group(gid)
    if (
        str(cb.from_user.id) != actor
        or not group
        or not owns_group(app, group)
        or not await app.ranks.allowed(gid, cb.from_user.id, action)
    ):
        await cb.answer("Откройте свой список командой /" + action, show_alert=True)
        return
    await app.gw.edit_message(
        gid, cb.message.message_id, *await _list_page(app, gid, action, cb.from_user.id, int(page))
    )
    await cb.answer()


# ---------- вернуть участника ----------
INVITE_TTL = 86400


async def _add_back(app: AppContext, message: Message, rank: Rank, target: tuple[int, str]) -> None:
    """Telegram не даёт боту добавить человека самому. Поэтому: разбанить (если
    забанен), сделать одноразовую ссылку на сутки и отдать её человеку в личку —
    или тому, кто вернул, чтобы переслал."""
    if message.from_user is None:
        return
    chat_id = message.chat.id
    target_id, target_name = target
    actor = message.from_user
    if target_id == app.gw.bot_id:
        await _tell(app, message, texts.mod_target_bot("add"))
        return
    info = await app.perms.member(chat_id, target_id, fresh=True)
    if info is not None and info.is_member:
        await _tell(app, message, texts.ADD_ALREADY)
        return
    banned = info is not None and info.status == "kicked"
    if banned and rank < await app.ranks.required(chat_id, "unban"):
        await _tell(app, message, texts.ADD_BANNED_RANK)
        return
    rights = await app.perms.bot_rights(chat_id)
    if not (rights and rights.can_invite_users):
        await _tell(app, message, texts.mod_bot_rights("«Пригласительные ссылки»"))
        return
    if banned:
        if not (rights.can_restrict_members and await app.gw.unban(chat_id, target_id)):
            await _tell(app, message, texts.MOD_FAILED)
            return
        await app.repo.remove_ban(chat_id, target_id)
    link = await app.gw.create_invite(chat_id, texts.invite_return(target_id), app.repo.now() + INVITE_TTL)
    if link is None:
        await _tell(app, message, texts.MOD_FAILED)
        return

    who = mention(target_id, target_name)
    title = message.chat.title or ""
    delivered_by = None  # None — ссылка ушла самому человеку
    if not (
        await app.repo.has_started(target_id)
        and await app.gw.send_message(target_id, texts.add_invite_dm(title), kb.join_link(link))
    ):
        delivered_by = mention(actor.id, _name(actor))
        note = texts.add_link_for_admin(who, link)
        if not await app.gw.send_ephemeral(chat_id, actor.id, note) and not (
            await app.repo.has_started(actor.id) and await app.gw.send_message(actor.id, note)
        ):
            await app.tidy.transient(chat_id, note, delay=INFO_DELAY)
    await app.gw.send_message(chat_id, texts.add_done(who, banned, delivered_by))
    await _journal(app, message, "add", target, texts.JOURNAL_BAN_THEN_UNBAN if banned else "")
    log.info("Возврат %s в %s от %s (разбан: %s)", target_id, chat_id, actor.id, banned)


# ---------- банлист и амнистия ----------
_amnesty_running: set[int] = set()


async def _amnesty_ask(app: AppContext, message: Message) -> None:
    if message.from_user is None:
        return
    chat_id = message.chat.id
    bans = await app.repo.active_bans(chat_id)
    if not bans:
        await _tell(app, message, texts.AMNESTY_EMPTY)
        return
    actor = message.from_user
    text = texts.amnesty_ask(len(bans), mention(actor.id, _name(actor)))
    nonce = secrets.token_urlsafe(9)
    app.confirmations.set(("amnesty", chat_id, actor.id), nonce, INFO_DELAY)
    await app.tidy.transient(chat_id, text, kb.amnesty_confirm(actor.id, nonce), delay=INFO_DELAY)


@router.callback_query(F.data.startswith("am:"))
async def amnesty_button(cb: CallbackQuery, app: AppContext) -> None:
    """Кнопка подтверждения амнистии: нажать может только тот, кто её объявил."""
    if cb.data is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    try:
        _, uid_s, choice, nonce = cb.data.split(":")
        uid = int(uid_s)
    except ValueError:
        await cb.answer()
        return
    if cb.message is None or cb.from_user.id != uid:
        await cb.answer(texts.AMNESTY_FOREIGN_BUTTON, show_alert=True)
        return
    chat_id = cb.message.chat.id
    group = await app.repo.get_group(chat_id)
    if not group or not owns_group(app, group):
        await cb.answer("Группа недоступна.")
        return
    if not app.confirmations.consume(("amnesty", chat_id, uid), nonce):
        await cb.answer("Подтверждение устарело.", show_alert=True)
        return
    if choice != "y":
        await app.gw.delete_message(chat_id, cb.message.message_id)
        await cb.answer(texts.AMNESTY_CANCELLED)
        return
    rank = await app.ranks.of(chat_id, uid, fresh=True)
    need = await app.ranks.required(chat_id, "amnesty")
    if rank < need:
        await cb.answer(texts.mod_rank_low(TITLES[need]), show_alert=True)
        return
    if chat_id in _amnesty_running:
        await cb.answer(texts.AMNESTY_RUNNING)
        return
    _amnesty_running.add(chat_id)
    try:
        await cb.answer(texts.AMNESTY_STARTING)
        await app.gw.delete_message(chat_id, cb.message.message_id)
        done = failed = 0
        for ban in await app.repo.active_bans(chat_id):
            if await app.gw.unban(chat_id, ban.user_id):
                await app.repo.remove_ban(chat_id, ban.user_id)
                done += 1
            else:
                failed += 1
    finally:
        _amnesty_running.discard(chat_id)
    who = mention(uid, _name(cb.from_user))
    await app.gw.send_message(chat_id, texts.amnesty_done(done, failed, who))
    await app.journal.write(
        chat_id,
        texts.log_entry(
            "amnesty",
            cb.message.chat.title or "",
            [
                f"{texts.JOURNAL_ACTOR}{who}",
                f"{texts.JOURNAL_UNBANNED}{done}",
                f"{texts.JOURNAL_FAILED}{failed}" if failed else "",
            ],
        ),
    )
    log.info("Амнистия в %s от %s: %s разбанено, %s ошибок", chat_id, uid, done, failed)


# ---------- жалобы ----------
async def _report(app: AppContext, message: Message, cmd: ModCommand) -> None:
    if message.from_user is None:
        return
    chat_id = message.chat.id
    actor = message.from_user
    reply = _real_reply(message)
    if reply is None or reply.from_user is None or reply.sender_chat is not None:
        if cmd.explicit:
            await _whisper(app, message, texts.REPORT_NO_REPLY)
            return
        raise SkipHandler()
    culprit = reply.from_user
    if culprit.id == actor.id:
        await _whisper(app, message, texts.REPORT_SELF)
        return
    if culprit.id == app.gw.bot_id:
        return
    await app.gw.delete_message(chat_id, message.message_id)
    if app.reports.get(chat_id, reply.message_id) is not None:
        await _whisper(app, message, texts.REPORT_DUPLICATE)
        return
    if not app.reports.allow(chat_id, actor.id):
        await _whisper(app, message, texts.REPORT_COOLDOWN)
        return
    excerpt = reply.text or reply.caption or f"[{reply.content_type}]"
    report = Report(
        group_id=chat_id,
        group_title=message.chat.title or "",
        reporter_id=actor.id,
        reporter_name=_name(actor),
        target_id=culprit.id,
        target_name=_name(culprit),
        message_id=reply.message_id,
        excerpt=excerpt[:300],
        link=message_link(chat_id, message.chat.username, reply.message_id),
        reason=cmd.reason,
    )
    app.reports.add(report)
    markup = kb.report_actions(chat_id, culprit.id, reply.message_id)
    for member in await app.ranks.staff(chat_id):
        if len(report.dms) >= MAX_RECIPIENTS:
            break
        if member.rank < Rank.MODERATOR or member.user_id in (culprit.id, actor.id):
            continue
        if not await app.repo.has_started(member.user_id):
            continue
        mid = await app.gw.send_message(member.user_id, texts.report_dm(report), markup)
        if mid is not None:
            report.dms.append((member.user_id, mid))
    log.info("Жалоба в %s на %s от %s: получателей %s", chat_id, culprit.id, actor.id, len(report.dms))
    await _journal(
        app,
        message,
        "report",
        (culprit.id, report.target_name),
        f'<a href="{report.link}">{texts.JOURNAL_MESSAGE}</a>',
        f"{texts.JOURNAL_REASON}{cmd.reason}" if cmd.reason else "",
    )
    await _whisper(app, message, texts.report_sent(len(report.dms)) if report.dms else texts.REPORT_NOBODY)
