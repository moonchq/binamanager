"""Кнопки панели настроек. Каждое нажатие заново проверяет, что нажавший —
администратор группы, иначе кнопку из чужого сообщения можно было бы
переслать и нажать."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery

from .. import keyboards, texts
from ..context import AppContext
from .private import PanelInput

router = Router(name="panel")


def _parse(data: str) -> tuple[int, str]:
    _, gid, rest = data.split(":", 2)
    return int(gid), rest


async def _authorized(cb: CallbackQuery, app: AppContext, gid: int) -> bool:
    if cb.message is None or cb.message.chat.type != "private":
        await cb.answer("Панель работает только в личных сообщениях.", show_alert=True)
        return False
    if await app.repo.get_group(gid) is None:
        await cb.answer("Группа не подключена.", show_alert=True)
        return False
    if not await app.perms.is_admin(gid, cb.from_user.id, fresh=True):
        await cb.answer("Только для администраторов этой группы.", show_alert=True)
        return False
    return True


async def _show_panel(cb: CallbackQuery, app: AppContext, gid: int) -> None:
    group = await app.repo.get_group(gid)
    resources = await app.repo.list_resources(gid)
    await app.gw.edit_message(cb.message.chat.id, cb.message.message_id, texts.panel(group, resources), keyboards.panel(group))


@router.callback_query(F.data.startswith("pn:"))
async def open_panel(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    gid = int(cb.data.split(":", 1)[1])
    if not await _authorized(cb, app, gid):
        return
    await state.clear()
    await _show_panel(cb, app, gid)
    await cb.answer()


@router.callback_query(F.data.startswith("pa:"))
async def panel_action(cb: CallbackQuery, app: AppContext, state: FSMContext) -> None:
    gid, action = _parse(cb.data)
    if not await _authorized(cb, app, gid):
        return
    group = await app.repo.get_group(gid)
    chat_id, msg_id = cb.message.chat.id, cb.message.message_id

    if action == "tsub":
        await app.repo.update_group(gid, sub_enabled=not group.sub_enabled)
        await _show_panel(cb, app, gid)
    elif action == "tflood":
        await app.repo.update_group(gid, flood_enabled=not group.flood_enabled)
        await _show_panel(cb, app, gid)
    elif action == "list":
        resources = await app.repo.list_resources(gid)
        await app.gw.edit_message(chat_id, msg_id, texts.resources_list(group, resources), keyboards.back(gid))
    elif action == "del":
        resources = await app.repo.list_resources(gid)
        if not resources:
            await cb.answer("Список ресурсов пуст.", show_alert=True)
            return
        await app.gw.edit_message(
            chat_id, msg_id, "<h4>➖ Какой ресурс удалить?</h4>", keyboards.delete_resources(gid, resources)
        )
    else:
        prompts = {
            "add": (PanelInput.resource, texts.ASK_RESOURCE),
            "trust": (PanelInput.trusted, texts.ASK_TRUSTED),
            "cth": (PanelInput.captcha, texts.ask_captcha(group)),
            "mute": (PanelInput.mute, texts.ask_mute(group)),
        }
        if action not in prompts:
            await cb.answer()
            return
        st, prompt = prompts[action]
        await state.set_state(st)
        await state.update_data(group_id=gid)
        await app.gw.edit_message(chat_id, msg_id, prompt, keyboards.back(gid))
    await cb.answer()


@router.callback_query(F.data.startswith("pd:"))
async def delete_resource(cb: CallbackQuery, app: AppContext) -> None:
    gid, rid = _parse(cb.data)
    if not await _authorized(cb, app, gid):
        return
    removed = await app.repo.delete_resource(gid, int(rid))
    await cb.answer("Удалено" if removed else "Уже удалено")
    resources = await app.repo.list_resources(gid)
    group = await app.repo.get_group(gid)
    if resources:
        await app.gw.edit_message(
            cb.message.chat.id, cb.message.message_id, "<h4>➖ Какой ресурс удалить?</h4>",
            keyboards.delete_resources(gid, resources),
        )
    else:
        await app.gw.edit_message(
            cb.message.chat.id, cb.message.message_id, texts.panel(group, resources), keyboards.panel(group)
        )
