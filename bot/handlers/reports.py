"""Кнопки жалобы в личке модератора: удалить, мут на час, бан, отклонить.
Каждое нажатие заново проверяет ранг нажавшего в группе."""

from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.types import CallbackQuery

from .. import texts
from ..context import AppContext
from ..rich import mention
from ..services.ranks import TITLES, Rank, can_act_on

log = logging.getLogger(__name__)
router = Router(name="reports")

NEED = {"d": Rank.MODERATOR, "m": Rank.MODERATOR, "b": Rank.ADMIN, "x": Rank.MODERATOR}
ACTION = {"d": "del", "m": "mute", "b": "ban"}  # права берутся из настроек группы («доступ»)
REPORT_MUTE = 3600


def _name(user) -> str:
    return user.full_name or (f"@{user.username}" if user.username else str(user.id))


@router.callback_query(F.data.startswith("rp:"))
async def report_action(cb: CallbackQuery, app: AppContext) -> None:
    if cb.data is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    try:
        _, gid_s, uid_s, mid_s, decision = cb.data.split(":")
        gid, uid, mid = int(gid_s), int(uid_s), int(mid_s)
    except ValueError:
        await cb.answer()
        return
    if decision not in NEED:
        await cb.answer()
        return
    presser = cb.from_user
    rank = await app.ranks.of(gid, presser.id, fresh=True)
    need = await app.ranks.required(gid, ACTION[decision]) if decision in ACTION else NEED[decision]
    if rank < need:
        await cb.answer(texts.mod_rank_low(TITLES[need]), show_alert=True)
        return
    report = app.reports.get(gid, mid)
    from .common import owns_group

    group = await app.repo.get_group(gid)
    if not group or not owns_group(app, group) or not report or report.target_id != uid:
        await cb.answer("Эта жалоба устарела.", show_alert=True)
        return
    if report.resolved:
        await cb.answer(texts.REPORT_ALREADY_RESOLVED, show_alert=True)
        await _refresh(app, cb, report.resolved)
        return

    if decision in ("m", "b"):
        target_rank = await app.ranks.of(gid, uid, fresh=True)
        info = await app.perms.member(gid, uid, fresh=True)
        if uid == app.gw.bot_id or not can_act_on(rank, target_rank) or (info is not None and info.is_admin):
            await cb.answer(texts.REPORT_CANNOT_PUNISH, show_alert=True)
            return
        bot = await app.perms.bot_rights(gid)
        if not (bot and bot.can_restrict_members):
            await cb.answer(texts.mod_bot_rights("«Блокировка участников»"), show_alert=True)
            return

    if report.resolved or report.processing:
        await cb.answer(texts.REPORT_ALREADY_RESOLVED, show_alert=True)
        return
    report.processing = True
    ok = True
    target_name = report.target_name if report else f"ID {uid}"
    who = mention(uid, target_name)
    if decision == "m":
        ok = await app.gw.restrict(gid, uid, app.repo.now() + REPORT_MUTE)
        if ok:
            await app.repo.add_punishment(gid, uid, "mod_mute", texts.MOD_REASON_REPORT, REPORT_MUTE)
            await app.repo.add_mute(
                gid,
                uid,
                report.target_name if report else None,
                app.repo.now() + REPORT_MUTE,
                texts.MOD_REASON_REPORT,
                presser.id,
            )
            await app.gw.send_message(gid, texts.mod_done("mute", who, "на 1 час", "по жалобе"))
    elif decision == "b":
        ok = await app.gw.ban(gid, uid, 0)
        if ok:
            await app.repo.add_punishment(gid, uid, "mod_ban", texts.MOD_REASON_REPORT)
            await app.repo.add_ban(
                gid, uid, report.target_name if report else None, 0, texts.MOD_REASON_REPORT, presser.id
            )
            await app.gw.send_message(gid, texts.mod_done("ban", who, "навсегда", "по жалобе"))
    if not ok:
        report.processing = False
        await cb.answer(texts.MOD_FAILED, show_alert=True)
        return
    if decision in ("d", "m", "b"):
        await app.gw.delete_message(gid, mid)

    resolution = texts.report_resolved(decision, presser.id, _name(presser))
    if report is not None:
        report.resolved = resolution
        for chat_id, message_id in report.dms:
            await app.gw.edit_message(chat_id, message_id, texts.report_dm(report))
    else:
        await _refresh(app, cb, resolution)
    group = await app.repo.get_group(gid)
    await app.journal.write(
        gid,
        texts.log_entry(
            "resolve",
            group.title if group else str(gid),
            [
                f"{texts.JOURNAL_ACTOR}{mention(presser.id, _name(presser))}",
                f"{texts.JOURNAL_TARGET}{who} (ID <code>{uid}</code>)",
                f"Решение: {texts.REPORT_DECISIONS[decision]}",
            ],
        ),
    )
    log.info("Жалоба %s/%s: %s (%s)", gid, mid, decision, presser.id)
    await cb.answer(texts.REPORT_DONE)


async def _refresh(app: AppContext, cb: CallbackQuery, resolution: str) -> None:
    """Обновить копию жалобы, по которой нажали (если других копий бот не помнит)."""
    if cb.message is None:
        return
    body = cb.message.html_text if hasattr(cb.message, "html_text") else ""
    if resolution not in body:
        await app.gw.edit_message(cb.message.chat.id, cb.message.message_id, f"{body}\n\n{resolution}")
