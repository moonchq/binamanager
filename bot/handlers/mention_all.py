"""«/all», «алл», «@all», «все сюда» — массовый призыв участников.

Telegram не даёт ботам полный список участников, поэтому бот зовёт тех, кого
накопил из сообщений и событий chat_member (см. services/mentions.py).
Поддерживаются медиа, шаблоны, фильтры, отказы участников, паузы, разбиение
больших призывов и история. Право — «all» (по умолчанию администратор,
меняется командой «доступ все 1»); отдельным администраторам можно выдать
личное разрешение в панели «Настройки → Призывы»."""

from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.filters import Filter, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message, MessageOriginUser

from .. import emoji as ce
from .. import keyboards as kb
from .. import texts
from ..context import AppContext
from ..rich import mention
from ..services.cache import TTLCache
from ..services.mentions import (
    MediaRef,
    dump_allowed_ids,
    media_from_command,
    media_from_message,
    parse_allowed_ids,
    parse_template_input,
)
from ..services.ranks import TITLES, Rank
from .common import can_configure, owns_group, require_group
from .moderation import _journal, _name, _tell

log = logging.getLogger(__name__)
router = Router(name="mention_all")

WORDS = frozenset({"all", "алл", "олл", "@all", "@алл", "@все", "@everyone", "everyone"})
PHRASES = ("все сюда", "всем сюда")
CHUNK = 5
MAX_PEOPLE = 50
DAYS = 30
PAUSE = 300
_paused: TTLCache[int] = TTLCache(max_size=10_000)

OPTOUT_ON = frozenset({"off", "optout", "не звать", "не упоминать", "отписаться"})
OPTOUT_OFF = frozenset({"on", "optin", "звать", "вернуть"})
TEMPLATE_HEADS = frozenset({"шаблон", "tpl", "template", "шаб"})


class MentionInput(StatesGroup):
    template = State()
    exclusion = State()
    allowed = State()


def _parse(text: str | None, bot_username: str) -> str | None:
    """Текст после команды ('' — без текста) или None — это не /all."""
    if not text:
        return None
    t = text.strip()
    low = t.lower()
    for p in PHRASES:
        if low == p or low.startswith((p + " ", p + "\n", p + "!")):
            return t[len(p) :].lstrip(" !\n")
    parts = t.split(maxsplit=1)
    head = parts[0].lower()
    if head[:1] in "/!.":
        head = head[1:]
    if not head.startswith("@"):  # «/all@binaupbot» — команда другому боту не нам
        head, _, at = head.partition("@")
        if at and at != bot_username.lower():
            return None
    if head not in WORDS:
        return None
    return parts[1].strip() if len(parts) > 1 else ""


def _split_template(rest: str) -> tuple[str | None, str]:
    """«шаблон имя [доп. текст]» → (имя, доп. текст); иначе (None, весь rest)."""
    parts = rest.split(maxsplit=1)
    if parts and parts[0].lower() in TEMPLATE_HEADS:
        if len(parts) < 2:
            return "", ""
        name, _, extra = parts[1].partition(" ")
        return name.lstrip("@").lower(), extra.strip()
    return None, rest


class AllFilter(Filter):
    async def __call__(self, message: Message, app: AppContext) -> bool | dict:
        if message.chat.type not in ("group", "supergroup") or message.from_user is None:
            return False
        if message.sender_chat is not None or message.from_user.is_bot:
            return False
        rest = _parse(message.text or message.caption, app.bot_username)
        return False if rest is None else {"rest": rest}


async def _record(app: AppContext, group, actor, result, template, media, extra: str) -> None:
    await app.repo.add_mention_log(
        group.chat_id,
        actor.id,
        _name(actor),
        result.found,
        result.sent,
        result.messages,
        result.errors,
        template_name=(template.name if template else None),
        media_kind=(media.kind if media is not None else None),
        text_preview=extra or (template.body if template else ""),
        coverage_known=result.coverage_known,
        coverage_total=result.coverage_total,
    )


@router.message(AllFilter())
async def mention_all(message: Message, app: AppContext, rest: str) -> None:
    if message.from_user is None:
        return
    chat_id, actor = message.chat.id, message.from_user
    group = await app.repo.get_group(chat_id)
    if group is None or not owns_group(app, group):
        raise SkipHandler()

    # Участник может сам отказаться от массовых призывов (и включить обратно).
    opt = rest.strip().lower()
    if opt in OPTOUT_ON or opt in OPTOUT_OFF:
        want_out = opt in OPTOUT_ON
        changed = await app.repo.set_mention_optout(chat_id, actor.id, want_out)
        if changed:
            await _tell(app, message, texts.ALL_OPTOUT_ON if want_out else texts.ALL_OPTOUT_OFF)
        else:
            await _tell(app, message, texts.ALL_OPTOUT_NONE)
        return

    allowed_ids = parse_allowed_ids(group.mention_allowed_ids)
    rank = await app.ranks.of(chat_id, actor.id, fresh=True)
    need = await app.ranks.required(chat_id, "all")
    if actor.id not in allowed_ids and rank < need:
        if rank == Rank.NONE:
            raise SkipHandler()  # обычное сообщение
        await _tell(app, message, texts.mod_rank_low(TITLES[need]))
        return
    if not group.mention_enabled:
        await _tell(app, message, texts.ALL_OFF)
        return

    tpl_name, extra = _split_template(rest)
    template = None
    if tpl_name is not None:
        if not tpl_name:
            await _tell(app, message, texts.ALL_TEMPLATE_MISSING)
            return
        template = await app.repo.get_mention_template(chat_id, tpl_name)
        if template is None:
            await _tell(app, message, texts.ALL_TEMPLATE_MISSING)
            return

    now = app.repo.now()
    cooldown = max(0, int(group.mention_cooldown or 0))
    until = _paused.get((app.gw.bot_id, chat_id)) if cooldown else None
    if until is not None and until > now:
        await _tell(app, message, texts.all_wait(max(1, (until - now + 59) // 60)))
        return

    media = media_from_command(message) if group.mention_media_enabled else None
    if (
        media is None
        and template is not None
        and group.mention_media_enabled
        and template.media_kind
        and template.media_file_id
    ):
        # Медиа из шаблона тоже попадает в журнал и подпись уведомления.
        media = MediaRef(template.media_kind, template.media_file_id)
    who = mention(actor.id, _name(actor))
    if app.mentions.initiator(chat_id) is not None:
        await _tell(app, message, "Призыв уже идёт. Чтобы остановить, отправьте /stopall.")
        return
    if cooldown:
        _paused.set((app.gw.bot_id, chat_id), now + cooldown, cooldown)
    result = await app.mentions.summon(app.gw, group, actor.id, who, template=template, extra=extra, media=media)
    await _record(app, group, actor, result, template, media, extra)
    if result.found == 0:
        if cooldown:
            _paused.pop((app.gw.bot_id, chat_id))  # некого звать — паузу не тратим
        await _tell(app, message, texts.ALL_NOBODY)
        return

    tpl_label = f"{texts.AL_LOG_TEMPLATE}{template.name}" if template else ""
    media_label = f"{texts.AL_LOG_MEDIA}{media.kind}" if media is not None else ""
    lines = [
        f"{texts.AL_LOG_FOUND}{result.found}",
        f"{texts.AL_LOG_SENT}{result.sent}",
        f"{texts.AL_LOG_MESSAGES}{result.messages}",
        f"{texts.AL_LOG_ERRORS}{result.errors}",
        f"{texts.AL_LOG_COVERAGE}{texts.all_coverage(result.coverage_known, result.coverage_total)}",
    ]
    if tpl_label:
        lines.append(tpl_label)
    if media_label:
        lines.append(media_label)
    if extra:
        lines.append(f"{texts.AL_LOG_TEXT}{extra}")
    await _journal(app, message, "all", None, *lines)
    if result.sent == 0 and result.errors:
        await _tell(app, message, texts.error(texts.AL_SEND_FAILED))
    log.info(
        "/all в %s от %s: найдено %s, отправлено %s, сообщений %s, ошибок %s",
        chat_id,
        actor.id,
        result.found,
        result.sent,
        result.messages,
        result.errors,
    )


# =====================================================================
# Панель: «Настройки → Призывы»
# =====================================================================
def _is_mention_cb(data: str | None) -> bool:
    if not data or not data.startswith("pa:"):
        return False
    parts = data.split(":", 2)
    return len(parts) == 3 and parts[2].startswith("al")


async def _panel_auth(cb: CallbackQuery, app: AppContext, gid: int) -> bool:
    if cb.message is None or cb.message.chat.type != "private":
        await cb.answer(texts.PANEL_PRIVATE_ONLY, show_alert=True)
        return False
    if await app.repo.get_group(gid) is None:
        await cb.answer(texts.GROUP_NOT_CONNECTED, show_alert=True)
        return False
    if not await can_configure(app, gid, cb.from_user.id):
        await cb.answer(texts.NOT_SETTINGS_SHORT, show_alert=True)
        return False
    return True


async def _edit(cb: CallbackQuery, app: AppContext, text: str, markup) -> None:
    if cb.message is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    await app.gw.edit_message(cb.message.chat.id, cb.message.message_id, text, markup)


async def _main_view(app: AppContext, gid: int) -> tuple[str, InlineKeyboardMarkup]:
    group = require_group(await app.repo.get_group(gid))
    known = await app.repo.count_group_members(gid)
    total = await app.mentions.member_count(app.gw, gid)
    templates = await app.repo.list_mention_templates(gid)
    exclusions = await app.repo.list_mention_exclusions(gid)
    optouts = await app.repo.count_mention_optouts(gid)
    allowed = parse_allowed_ids(group.mention_allowed_ids)
    need = await app.ranks.required(gid, "all")
    text = texts.mentions_view(
        group,
        known=known,
        total=total,
        templates=len(templates),
        exclusions=len(exclusions),
        optouts=optouts,
        allowed=len(allowed),
        rank_title=TITLES[need],
    )
    return text, kb.mention_menu(group)


async def _templates_view(app: AppContext, gid: int) -> tuple[str, InlineKeyboardMarkup]:
    group = require_group(await app.repo.get_group(gid))
    items = await app.repo.list_mention_templates(gid)
    return texts.mentions_templates_view(group, items), kb.mention_templates_kb(gid, items)


async def _exclusions_view(app: AppContext, gid: int) -> tuple[str, InlineKeyboardMarkup]:
    group = require_group(await app.repo.get_group(gid))
    exclusions = await app.repo.list_mention_exclusions(gid)
    optouts = await app.repo.count_mention_optouts(gid)
    return (texts.mentions_exclusions_view(group, exclusions, optouts), kb.mention_exclusions_kb(group, exclusions))


async def _allowed_view(app: AppContext, gid: int) -> tuple[str, InlineKeyboardMarkup]:
    group = require_group(await app.repo.get_group(gid))
    ids = parse_allowed_ids(group.mention_allowed_ids)
    need = await app.ranks.required(gid, "all")
    return texts.mentions_allowed_view(group, ids, TITLES[need]), kb.mention_allowed_kb(gid, ids)


async def _delays_view(app: AppContext, gid: int) -> tuple[str, InlineKeyboardMarkup]:
    group = require_group(await app.repo.get_group(gid))
    return texts.mentions_delays_view(group), kb.mention_delays_kb(group)


@router.callback_query(F.data.func(_is_mention_cb))
async def mention_panel_cb(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    if cb.data is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    _, gid_s, action = cb.data.split(":", 2)
    gid = int(gid_s)
    if not await _panel_auth(cb, app, gid):
        return
    await state.clear()
    name, _, arg = action.partition(":")
    group = require_group(await app.repo.get_group(gid))

    if name == "al":
        text, markup = await _main_view(app, gid)
        await _edit(cb, app, text, markup)
        await cb.answer()
        return
    if name == "al_toggle":
        new = require_group(await app.repo.update_group(gid, mention_enabled=not group.mention_enabled))
        text, markup = await _main_view(app, gid)
        await _edit(cb, app, text, markup)
        await cb.answer(texts.AL_TOGGLE_ON if new.mention_enabled else texts.AL_TOGGLE_OFF)
        return
    if name == "al_media":
        new = require_group(await app.repo.update_group(gid, mention_media_enabled=not group.mention_media_enabled))
        text, markup = await _main_view(app, gid)
        await _edit(cb, app, text, markup)
        await cb.answer(texts.AL_MEDIA_ON if new.mention_media_enabled else texts.AL_MEDIA_OFF)
        return
    if name == "al_cat":
        cat = "all" if group.mention_category != "all" else "active"
        await app.repo.update_group(gid, mention_category=cat)
        text, markup = await _main_view(app, gid)
        await _edit(cb, app, text, markup)
        await cb.answer(texts.AL_CATEGORY_ALL if cat == "all" else texts.AL_CATEGORY_ACTIVE)
        return
    toggles = texts.AL_TOGGLES
    if name in toggles:
        field, label = toggles[name]
        await app.repo.update_group(gid, **{field: not getattr(group, field)})
        text, markup = await _exclusions_view(app, gid)
        await _edit(cb, app, text, markup)
        fresh = require_group(await app.repo.get_group(gid))
        await cb.answer(texts.al_exclude_answer(label, bool(getattr(fresh, field))))
        return
    if name == "al_tpls":
        text, markup = await _templates_view(app, gid)
        await _edit(cb, app, text, markup)
        await cb.answer()
        return
    if name == "al_tpls_back" or name == "al_delays_back":
        text, markup = await _main_view(app, gid)
        await _edit(cb, app, text, markup)
        await cb.answer()
        return
    if name == "al_tpladd":
        await state.set_state(MentionInput.template)
        await state.update_data(group_id=gid)
        await _edit(cb, app, texts.MENTION_TEMPLATE_PROMPT, kb.panel_back(gid, "al_tpls", texts.BACK_BTN))
        await cb.answer()
        return
    if name == "al_tpldel":
        try:
            tid = int(arg)
        except ValueError:
            await cb.answer(texts.AL_BAD_TEMPLATE, show_alert=True)
            return
        removed = await app.repo.delete_mention_template(gid, tid)
        text, markup = await _templates_view(app, gid)
        await _edit(cb, app, text, markup)
        await cb.answer(texts.AL_TEMPLATE_REMOVED if removed else texts.AL_TEMPLATE_ALREADY_REMOVED)
        return
    if name == "al_excs":
        text, markup = await _exclusions_view(app, gid)
        await _edit(cb, app, text, markup)
        await cb.answer()
        return
    if name == "al_excadd":
        await state.set_state(MentionInput.exclusion)
        await state.update_data(group_id=gid)
        await _edit(cb, app, texts.AL_EXCLUSION_PROMPT, kb.panel_back(gid, "al_excs", texts.BACK_BTN))
        await cb.answer()
        return
    if name == "al_excdel":
        try:
            uid = int(arg)
        except ValueError:
            await cb.answer(texts.AL_BAD_ID, show_alert=True)
            return
        removed = await app.repo.remove_mention_exclusion(gid, uid)
        text, markup = await _exclusions_view(app, gid)
        await _edit(cb, app, text, markup)
        await cb.answer(texts.AL_EXCLUSION_REMOVED if removed else texts.AL_EXCLUSION_ALREADY_GONE)
        return
    if name == "al_allow":
        text, markup = await _allowed_view(app, gid)
        await _edit(cb, app, text, markup)
        await cb.answer()
        return
    if name == "al_allowadd":
        await state.set_state(MentionInput.allowed)
        await state.update_data(group_id=gid)
        await _edit(cb, app, texts.AL_ALLOW_PROMPT, kb.panel_back(gid, "al_allow", texts.BACK_BTN))
        await cb.answer()
        return
    if name == "al_allowdel":
        try:
            uid = int(arg)
        except ValueError:
            await cb.answer(texts.AL_BAD_ID, show_alert=True)
            return
        ids = [i for i in parse_allowed_ids(group.mention_allowed_ids) if i != uid]
        await app.repo.update_group(gid, mention_allowed_ids=dump_allowed_ids(ids))
        text, markup = await _allowed_view(app, gid)
        await _edit(cb, app, text, markup)
        await cb.answer(texts.AL_ALLOW_REMOVED)
        return
    if name == "al_delays":
        text, markup = await _delays_view(app, gid)
        await _edit(cb, app, text, markup)
        await cb.answer()
        return
    if name == "al_cd":
        try:
            sec = int(arg)
        except ValueError:
            await cb.answer(texts.AL_BAD_DELAY, show_alert=True)
            return
        if sec not in (0, 60, 300, 900, 1800):
            await cb.answer(texts.AL_UNKNOWN_OPTION, show_alert=True)
            return
        await app.repo.update_group(gid, mention_cooldown=sec)
        text, markup = await _delays_view(app, gid)
        await _edit(cb, app, text, markup)
        await cb.answer(texts.AL_COOLDOWN_SAVED)
        return
    if name == "al_int":
        try:
            sec = int(arg)
        except ValueError:
            await cb.answer(texts.AL_BAD_INTERVAL, show_alert=True)
            return
        if sec not in (0, 1, 2, 3):
            await cb.answer(texts.AL_UNKNOWN_OPTION, show_alert=True)
            return
        await app.repo.update_group(gid, mention_interval=sec)
        text, markup = await _delays_view(app, gid)
        await _edit(cb, app, text, markup)
        await cb.answer(texts.AL_INTERVAL_SAVED)
        return
    if name == "al_hist":
        logs = await app.repo.list_mention_logs(gid, 10)
        await _edit(cb, app, texts.mentions_history_view(group, logs), kb.panel_back(gid, "al", texts.BACK_BTN))
        await cb.answer()
        return
    text, markup = await _main_view(app, gid)
    await _edit(cb, app, text, markup)
    await cb.answer()


# ---------- ввод из панели ----------
async def _state_group(message: Message, app: AppContext, state: FSMContext) -> int | None:
    if message.from_user is None:
        return None
    gid = (await state.get_data()).get("group_id")
    if gid is None or not await can_configure(app, gid, message.from_user.id):
        await state.clear()
        await app.tidy.transient(message.chat.id, texts.NOT_SETTINGS)
        return None
    return int(gid)


async def _resolve_user(message: Message, app: AppContext) -> tuple[int, str] | None:
    origin = message.forward_origin
    if isinstance(origin, MessageOriginUser):
        u = origin.sender_user
        return u.id, u.full_name or (f"@{u.username}" if u.username else str(u.id))
    if origin is not None:
        return None
    text = (message.text or "").strip()
    if text.isdigit():
        return int(text), f"ID {text}"
    if text.startswith("@") and len(text) > 1:
        uid = await app.repo.user_by_username(text)
        if uid is not None:
            return uid, text
    return None


async def _cancel_input(message: Message, app: AppContext, state: FSMContext) -> bool:
    """Отмена ввода из панели (иначе наш state перехватит кнопку «Отмена»)."""
    if not kb.menu_text(kb.BTN_CANCEL)(message.text):
        return False
    await state.clear()
    await app.tidy.transient(message.chat.id, texts.CANCELLED)
    return True


async def _send_mention_panel(app: AppContext, chat_id: int, gid: int, view: str = "main") -> None:
    if view == "templates":
        text, markup = await _templates_view(app, gid)
    elif view == "exclusions":
        text, markup = await _exclusions_view(app, gid)
    elif view == "allowed":
        text, markup = await _allowed_view(app, gid)
    else:
        text, markup = await _main_view(app, gid)
    await app.gw.send_message(chat_id, text, markup)


@router.message(StateFilter(MentionInput.template), F.chat.type == "private")
async def input_template(message: Message, app: AppContext, state: FSMContext) -> None:
    if message.from_user is None:
        return
    if await _cancel_input(message, app, state):
        return
    gid = await _state_group(message, app, state)
    if gid is None:
        return
    data, problem = parse_template_input(message.text or message.caption)
    if problem or data is None:
        await app.tidy.transient(message.chat.id, texts.error(problem or "Проверьте шаблон"), delay=8)
        return
    media = media_from_message(message)
    tpl = await app.repo.save_mention_template(
        gid,
        data["name"],
        data["title"],
        data["body"],
        emoji=data["emoji"],
        style=data["style"],
        mention_mode=data["mention_mode"],
        layout=data["layout"],
        media_kind=(media.kind if media else None),
        media_file_id=(media.file_id if media else None),
        created_by=message.from_user.id,
    )
    await state.clear()
    await app.tidy.transient(message.chat.id, texts.al_template_saved(tpl.name))
    await _send_mention_panel(app, message.chat.id, gid, "templates")


@router.message(StateFilter(MentionInput.exclusion), F.chat.type == "private")
async def input_exclusion(message: Message, app: AppContext, state: FSMContext) -> None:
    if message.from_user is None:
        return
    if await _cancel_input(message, app, state):
        return
    gid = await _state_group(message, app, state)
    if gid is None:
        return
    found = await _resolve_user(message, app)
    if found is None:
        await app.tidy.transient(
            message.chat.id,
            texts.error(texts.AL_EXCLUSION_BAD_USER),
            delay=8,
        )
        return
    uid, name = found
    added = await app.repo.add_mention_exclusion(gid, uid, name, message.from_user.id)
    await state.clear()
    note = texts.AL_EXCLUSION_ADDED if added else texts.AL_EXCLUSION_ALREADY
    await app.tidy.transient(message.chat.id, f"{ce.BADGE} {note}")
    await _send_mention_panel(app, message.chat.id, gid, "exclusions")


@router.message(StateFilter(MentionInput.allowed), F.chat.type == "private")
async def input_allowed(message: Message, app: AppContext, state: FSMContext) -> None:
    if await _cancel_input(message, app, state):
        return
    gid = await _state_group(message, app, state)
    if gid is None:
        return
    found = await _resolve_user(message, app)
    if found is None:
        await app.tidy.transient(
            message.chat.id,
            texts.error(texts.AL_ALLOW_BAD_USER),
            delay=8,
        )
        return
    uid, _ = found
    info = await app.perms.member(gid, uid, fresh=True)
    if info is None or not info.is_admin:
        await app.tidy.transient(message.chat.id, texts.error(texts.AL_ALLOW_ONLY_ADMIN), delay=8)
        return
    group = require_group(await app.repo.get_group(gid))
    ids = parse_allowed_ids(group.mention_allowed_ids)
    if uid not in ids:
        ids.append(uid)
    await app.repo.update_group(gid, mention_allowed_ids=dump_allowed_ids(ids))
    await state.clear()
    await app.tidy.transient(message.chat.id, texts.success(texts.AL_ALLOW_ADDED))
    await _send_mention_panel(app, message.chat.id, gid, "allowed")
