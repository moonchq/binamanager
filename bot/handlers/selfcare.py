"""Самообслуживание разработчика и dev-меню /admin.

Доступ к /admin, ad:* и самообслуживанию — только фиксированный DEV_ID
основного бота (is_developer), а не OWNER_IDS и не группа.

В группах разработчик — обычный участник: его можно замьютить, забанить,
предупредить и понизить. Но он может сам с себя всё снять и сам поменять
себе ранг — в личке: /me (или «я») → Самообслуживание → группа → кнопки.
Каждое действие записывается в журнал группы, владелец группы может вернуть
всё обратно."""

from __future__ import annotations

import asyncio
import logging
import os
import time

from aiogram import Bot, F, Router
from aiogram.filters import Command, Filter
from aiogram.types import CallbackQuery, FSInputFile, InlineKeyboardMarkup, Message

from .. import emoji as ce
from .. import keyboards as kb
from .. import texts
from ..backup import caption, make_backup, postgres_backup
from ..context import AppContext
from ..rich import mention
from ..services.ranks import TITLES, Rank
from .common import admin_groups, group_invite, is_developer, owns_group, require_group

log = logging.getLogger(__name__)
router = Router(name="selfcare")

ME_WORDS = frozenset({"я", "/я", "me", "профиль", "/профиль", "profile"})
RANKS = {"r1": Rank.MODERATOR, "r2": Rank.ADMIN, "r3": Rank.HEAD, "r4": Rank.DEPUTY, "r0": Rank.NONE}
INVITE_TTL = 86400


class OwnerDM(Filter):
    async def __call__(self, message: Message, app: AppContext) -> bool:
        return (
            message.chat.type == "private" and message.from_user is not None and is_developer(app, message.from_user.id)
        )


def _groups_kb(groups) -> InlineKeyboardMarkup:
    rows = []
    for g in groups:
        row = [kb._btn(g.title[:60] or str(g.chat_id), ce.PERSON, callback_data=f"me:{g.chat_id}")]
        if g.invite_link:
            row.append(kb._btn(texts.SELF_BTN_OPEN, ce.PEOPLE, url=g.invite_link))
        rows.append(row)
    return kb._kb(rows)


def _card_kb(
    gid: int,
    rank: Rank,
    muted: bool,
    banned: bool,
    warns: int,
    trusted: bool,
    invite: str | None = None,
    link: str | None = None,
) -> InlineKeyboardMarkup:
    b = kb._btn
    rows = []
    fixes = []
    if muted:
        fixes.append(b(texts.SELF_BTN_UNMUTE, ce.MUTE, callback_data=f"me:{gid}:um", style="success"))
    if banned:
        fixes.append(b(texts.SELF_BTN_UNBAN, ce.SHIELD_CHECK, callback_data=f"me:{gid}:ub", style="success"))
    if warns:
        fixes.append(b(texts.SELF_BTN_UNWARN, ce.WARN, callback_data=f"me:{gid}:uw", style="success"))
    if fixes:
        rows.append(fixes)
    if invite:
        rows.append([b(texts.SELF_BTN_BACK_TO_GROUP, ce.PLUS, url=invite)])
    elif link:
        rows.append([b(texts.SELF_BTN_OPEN_GROUP, ce.PEOPLE, url=link)])
    if rank < Rank.OWNER:  # владелец группы в Telegram — ранг не меняется
        ranks = [(k, r) for k, r in RANKS.items() if r != rank]
        for i in range(0, len(ranks), 2):
            rows.append(
                [
                    b(
                        (texts.SELF_BTN_NO_RANK if r == Rank.NONE else TITLES[r]),
                        ce.PEOPLE,
                        callback_data=f"me:{gid}:{k}",
                    )
                    for k, r in ranks[i : i + 2]
                ]
            )
    rows.append(
        [
            b(
                texts.SELF_BTN_UNTRUST if trusted else texts.SELF_BTN_TRUST,
                ce.BADGE,
                callback_data=f"me:{gid}:{'ut' if trusted else 'tr'}",
            )
        ]
    )
    rows.append([b(texts.SELF_BTN_ALL_GROUPS, ce.BACK, callback_data="me")])
    return kb._kb(rows)


async def _state(app: AppContext, gid: int, uid: int) -> tuple[Rank, bool, bool, int, int, bool]:
    info = await app.perms.member(gid, uid, fresh=True)
    now = app.repo.now()
    muted = (info is not None and info.status == "restricted") or any(
        m.user_id == uid for m in await app.repo.active_mutes(gid)
    )
    banned = (info is not None and info.status == "kicked") or any(
        x.user_id == uid for x in await app.repo.active_bans(gid)
    )
    group = await app.repo.get_group(gid)
    limit = group.warn_limit if group else 3
    warns = len(await app.repo.active_warns(gid, uid, now))
    rank = await app.ranks.of(gid, uid)
    return rank, muted, banned, warns, limit, await app.repo.is_trusted(gid, uid)


async def _show_card(
    app: AppContext, chat_id: int, message_id: int | None, gid: int, uid: int, invite: str | None = None
) -> None:
    group = require_group(await app.repo.get_group(gid))
    rank, muted, banned, warns, limit, trusted = await _state(app, gid, uid)
    text = texts.self_card(group.title, TITLES[rank], muted, banned, warns, limit, trusted)
    link = None if invite else await group_invite(app, group)
    markup = _card_kb(gid, rank, muted, banned, warns, trusted, invite, link)
    if message_id is None:
        await app.gw.send_message(chat_id, text, markup)
    else:
        await app.gw.edit_message(chat_id, message_id, text, markup)


def _me_text(app: AppContext, user, groups: int) -> str:
    return texts.me_home(
        name=user.full_name,
        username=user.username,
        user_id=user.id,
        groups=groups,
        owner=is_developer(app, user.id),
    )


async def _show_me(app: AppContext, chat_id: int, message_id: int | None, user, profile: bool = False) -> None:
    await app.repo.mark_started(user.id, user.full_name, user.username)
    groups = await admin_groups(app, user.id)
    if profile:
        registered = await app.repo.user_started_at(user.id)
        balance = await app.repo.luna_balance(user.id)
        bots = await app.repo.list_personal_bots(user.id)
        stats = await app.repo.user_stats(user.id)
        text = texts.me_profile(
            user.full_name,
            user.username,
            user.id,
            len(groups),
            registered,
            balance,
            len(bots),
            is_developer(app, user.id),
            now=app.repo.now(),
            last_active=stats["last_active"],
            duel_stats=await app.repo.duels.stats(user.id),
            duel_icons=await app.duels.icons(),
            activity=(stats["day"] or 0, stats["week"] or 0, stats["month"] or 0, stats["all"] or 0),
        )
    else:
        text = _me_text(app, user, len(groups))
    markup = kb.me_menu(is_developer(app, user.id))
    if message_id is None:
        await app.gw.send_message(chat_id, text, markup)
    else:
        await app.gw.edit_message(chat_id, message_id, text, markup)


@router.message(F.chat.type == "private", Command("me", "profile"))
@router.message(
    F.chat.type == "private",
    F.text.func(lambda t: isinstance(t, str) and t.strip().lower() in ME_WORDS | {"мой профиль"}),
)
async def me(message: Message, app: AppContext) -> None:
    await _show_me(app, message.chat.id, None, message.from_user, profile=True)


@router.callback_query(F.data == "me")
@router.callback_query(F.data.startswith("me:"))
async def me_button(cb: CallbackQuery, app: AppContext) -> None:
    if cb.data is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    uid = cb.from_user.id
    if cb.message is None or cb.message.chat.type != "private":
        await cb.answer(texts.SELF_ONLY_OWNER, show_alert=True)
        return
    chat_id, mid = cb.message.chat.id, cb.message.message_id
    parts = cb.data.split(":")
    if len(parts) >= 2 and parts[1] in ("home", "profile", "help"):
        if parts[1] == "home":
            await _show_me(app, chat_id, mid, cb.from_user)
        elif parts[1] == "profile":
            await _show_me(app, chat_id, mid, cb.from_user, profile=True)
        else:
            await app.gw.edit_message(chat_id, mid, texts.me_help(app.bot_username), kb.me_back())
        await cb.answer()
        return
    if not is_developer(app, uid):
        await cb.answer(texts.SELF_ONLY_OWNER, show_alert=True)
        return
    if len(parts) == 1:
        groups = [g for g in await app.repo.list_groups() if owns_group(app, g)]
        await app.gw.edit_message(chat_id, mid, texts.self_groups(groups), _groups_kb(groups))
        await cb.answer()
        return
    gid = int(parts[1])
    group = await app.repo.get_group(gid)
    if group is None or not owns_group(app, group):
        await cb.answer(texts.GROUP_NOT_CONNECTED, show_alert=True)
        return
    if len(parts) == 2:
        await _show_card(app, chat_id, mid, gid, uid)
        await cb.answer()
        return
    if app.panel_owner_id:
        from ..services.owner_access import allowed

        async with app.repo.owner.lock(gid):
            creator = await allowed(app, gid, uid, cb.bot.id) if cb.bot else None
            if not creator:
                return
            await app.repo.owner.audit(gid, uid, creator, f"Самообслуживание · {parts[2]}")
            note, invite = await _apply(app, gid, cb, parts[2])
    else:
        note, invite = await _apply(app, gid, cb, parts[2])
    await _show_card(app, chat_id, mid, gid, uid, invite)
    await cb.answer(note)


async def _apply(app: AppContext, gid: int, cb: CallbackQuery, act: str) -> tuple[str, str | None]:
    """Выполнить действие над собой; (что ответить, ссылка-приглашение)."""
    uid = cb.from_user.id
    name = cb.from_user.full_name
    group = require_group(await app.repo.get_group(gid))
    invite = None
    if act == "um":
        if not await app.gw.unrestrict(gid, uid):
            return texts.MOD_FAILED, None
        await app.repo.remove_mute(gid, uid)
        app.flood.reset(gid, uid)
        await app.repo.set_flood_state(gid, uid, "normal")
        kind, line = "unmute", ""
    elif act == "ub":
        if not await app.gw.unban(gid, uid):
            return texts.MOD_FAILED, None
        await app.repo.remove_ban(gid, uid)
        invite = await app.gw.create_invite(gid, texts.invite_return(uid), app.repo.now() + INVITE_TTL)
        kind, line = "unban", ""
    elif act == "uw":
        await app.repo.clear_warns(gid, uid)
        kind, line = "unwarn", texts.SELF_WARNS_CLEARED
    elif act in ("tr", "ut"):
        if act == "tr":
            await app.repo.add_trusted(gid, uid, uid)
        else:
            await app.repo.remove_trusted(gid, uid)
        kind, line = ("trust" if act == "tr" else "untrust"), ""
    elif act in RANKS:
        old = await app.ranks.of(gid, uid, fresh=True)
        if old >= Rank.OWNER:
            return texts.MOD_OWNER_FIXED, None
        new = RANKS[act]
        await app.repo.set_rank(gid, uid, new, uid, name=name)
        kind = "promote" if new > old else "demote"
        line = texts.self_rank_line(TITLES[old], TITLES[new] if new else None)
        await app.journal.write(
            gid,
            texts.log_entry(
                kind, group.title, [f"Кто: {mention(uid, name)} (ID <code>{uid}</code>)", texts.SELF_NOTE, line]
            ),
        )
        log.info("Владелец бота %s сам себе в %s: ранг %s → %s", uid, gid, old, new)
        return texts.self_rank_done(TITLES[new] if new else texts.SELF_RANK_UNSET), None
    else:
        return "", None
    await app.journal.write(
        gid,
        texts.log_entry(
            kind, group.title, [f"Кто: {mention(uid, name)} (ID <code>{uid}</code>)", texts.SELF_NOTE, line]
        ),
    )
    log.info("Владелец бота %s сам себе в %s: %s", uid, gid, act)
    return texts.SELF_DONE[act], invite


# ---------- админ-меню ----------
ADMIN_WORDS = frozenset({texts.ADMIN_WORD, texts.ADMIN_WORD_ALT})


def _admin_kb() -> InlineKeyboardMarkup:
    b = kb._btn
    return kb._kb(
        [
            [
                b(texts.ADMIN_BTN_REFRESH, ce.GAUGE, callback_data="ad:menu"),
                b(texts.ADMIN_BTN_BACKUP, ce.LIST, callback_data="ad:backup"),
            ],
        ]
    )


def _memory_mb() -> float | None:
    try:
        with open("/proc/self/statm") as f:
            pages = int(f.read().split()[1])
        return pages * os.sysconf("SC_PAGE_SIZE") / 2**20
    except (OSError, ValueError, IndexError):
        return None


async def _admin_text(app: AppContext) -> str:
    now = app.repo.now()
    stats = await app.repo.bot_stats(now - 86400, now - 30 * 86400)
    db_mb = app.db_path.stat().st_size / 2**20 if app.db_path and app.db_path.exists() else None
    return texts.admin_menu(stats, time.monotonic() - app.started, _memory_mb(), db_mb)


@router.message(OwnerDM(), Command("admin"))
@router.message(OwnerDM(), F.text.func(kb.menu_text(kb.BTN_ADMIN)))
@router.message(OwnerDM(), F.text.func(lambda t: isinstance(t, str) and t.strip().lower() in ADMIN_WORDS))
async def admin_menu(message: Message, app: AppContext) -> None:
    await app.gw.send_message(message.chat.id, await _admin_text(app), _admin_kb())


@router.callback_query(F.data.startswith("ad:"))
async def admin_button(cb: CallbackQuery, app: AppContext, bot: Bot) -> None:
    if not is_developer(app, cb.from_user.id) or cb.message is None or cb.message.chat.type != "private":
        await cb.answer(texts.SELF_ONLY_OWNER, show_alert=True)
        return
    chat_id = cb.message.chat.id
    if cb.data == "ad:menu":
        await app.gw.edit_message(chat_id, cb.message.message_id, await _admin_text(app), _admin_kb())
        await cb.answer()
    elif cb.data == "ad:backup":
        if not app.postgres_url and (app.db_path is None or not app.db_path.exists()):
            await cb.answer(texts.BACKUP_NO_DB, show_alert=True)
            return
        await cb.answer(texts.BACKUP_PREPARING)
        if app.postgres_url:
            path = await asyncio.to_thread(postgres_backup, app.postgres_url)
        elif app.db_path:
            path = await asyncio.to_thread(make_backup, app.db_path)
        else:
            return
        await bot.send_document(chat_id, FSInputFile(path), caption=caption(path))
        log.info("Копия базы из админ-меню владельца %s: %s", cb.from_user.id, path.name)
    else:
        await cb.answer()
