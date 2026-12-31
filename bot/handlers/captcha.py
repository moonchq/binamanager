"""Ответы на CAPTCHA (кнопки в личных сообщениях)."""

from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.types import CallbackQuery

from .. import texts
from ..context import AppContext
from ..services.captcha import Answer, Issue

log = logging.getLogger(__name__)
router = Router(name="captcha")


@router.callback_query(F.data.startswith("cap:"))
async def captcha_answer(cb: CallbackQuery, app: AppContext) -> None:
    if cb.data is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    try:
        _, captcha_id, idx = cb.data.split(":", 2)
        option = int(idx)
    except ValueError:
        await cb.answer()
        return

    result, captcha = await app.captcha.answer(captcha_id, cb.from_user.id, option)
    msg = cb.message

    if result is Answer.FOREIGN:
        await cb.answer(texts.CAPTCHA_FOREIGN, show_alert=True)
        return
    if result is Answer.USED:
        await cb.answer(texts.CAPTCHA_USED, show_alert=True)
        return

    await cb.answer()
    if captcha is None:
        return
    group = await app.repo.get_group(captcha.group_id)
    title = group.title if group else ""

    if result is Answer.SOLVED:
        await app.guard.captcha_solved(captcha.group_id, cb.from_user.id)
        log.info("CAPTCHA пройдена: %s в %s", cb.from_user.id, captcha.group_id)
        if msg:
            await app.gw.edit_message(msg.chat.id, msg.message_id, texts.CAPTCHA_SOLVED)
        return

    issued = None
    # Новая задача — только если ограничение всё ещё действует.
    if group and await app.repo.get_flood_state(captcha.group_id, cb.from_user.id) == "suspicious":
        issued = await app.captcha.issue(captcha.group_id, cb.from_user.id, title, force=True)
    if issued is Issue.LIMIT:
        text = texts.CAPTCHA_LIMIT
    elif result is Answer.WRONG:
        text = texts.CAPTCHA_WRONG if issued is Issue.SENT else texts.CAPTCHA_WRONG_FINAL
    else:
        text = texts.CAPTCHA_EXPIRED
    if msg:
        await app.gw.edit_message(msg.chat.id, msg.message_id, text)
