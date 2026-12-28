"""Per-group editor for the existing violation -> escalation rules.

Detection stays in the corresponding modules (mat/NSFW, flood, ads); this UI
only edits the action ladder stored in punishment_settings. Every callback is
authorized against the selected group before reading or writing its settings.
"""

from __future__ import annotations

from aiogram import F, Router
from aiogram.types import CallbackQuery

from .. import emoji as ce
from .. import keyboards as kb
from ..context import AppContext
from ..rich import esc
from ..services.punishments import (
    ACTIONS,
    BAN_ACTIONS,
    MUTE_ACTIONS,
    Level,
    VIOLATIONS,
    describe_level,
    dump_levels,
    rules_from_setting,
)
from .common import can_configure

router = Router(name="punishment_panel")
KINDS = ("mat", "nsfw", "flood", "ad", "other")
LEVEL_ACTIONS = {
    "delete_only": "d", "warn": "w", "mute": "m", "ban": "b",
    "delete_warn": "dw", "delete_mute": "dm", "delete_ban": "db",
}
ACTION_BY_CODE = {v: k for k, v in LEVEL_ACTIONS.items()}


async def _auth(cb: CallbackQuery, app: AppContext, gid: int) -> bool:
    if cb.message is None or cb.message.chat.type != "private":
        await cb.answer("Настройки наказаний доступны в личной панели.", show_alert=True)
        return False
    if await app.repo.get_group(gid) is None:
        await cb.answer("Группа не подключена.", show_alert=True)
        return False
    if not await can_configure(app, gid, cb.from_user.id):
        from .. import texts
        await cb.answer(texts.NOT_SETTINGS_SHORT, show_alert=True)
        return False
    return True


async def _edit(cb: CallbackQuery, app: AppContext, text: str, markup) -> None:
    await app.gw.edit_message(cb.message.chat.id, cb.message.message_id, text, markup)


async def overview(app: AppContext, gid: int) -> tuple[str, object]:
    group = await app.repo.get_group(gid)
    rows = []
    for kind in KINDS:
        setting = await app.repo.get_punishment_setting(gid, kind)
        rules = rules_from_setting(setting, kind)
        state = "вкл" if rules.enabled else "выкл"
        line = describe_level(rules.levels[0]) if rules.levels else "игнорировать"
        rows.append((kind, f"{state} · {line}"))
    html = (
        f"<h3>{ce.WARN} Наказания · {esc(group.title)}</h3>"
        "<p>Обнаружение настраивается в разделах модерации. Здесь задаются "
        "действие и эскалация по повторным нарушениям.</p>"
        "<table bordered compact><tr><th>Категория</th><th>Правило</th></tr>"
        + "".join(f"<tr><td>{esc(VIOLATIONS[k])}</td><td>{esc(v)}</td></tr>" for k, v in rows)
        + "</table><footer>Выберите категорию, чтобы изменить уровни и действие.</footer>"
    )
    buttons = [
        [kb._btn(VIOLATIONS[k], ce.WARN, callback_data=f"pr:{gid}:k:{k}")]
        for k in KINDS
    ]
    buttons.append([kb._btn("Назад", ce.BACK, callback_data=f"pa:{gid}:mod")])
    return html, kb._kb(buttons)


async def _kind_view(app: AppContext, gid: int, kind: str) -> tuple[str, object]:
    group = await app.repo.get_group(gid)
    setting = await app.repo.get_punishment_setting(gid, kind)
    rules = rules_from_setting(setting, kind)
    lines = []
    for number in range(1, max(4, len(rules.levels)) + 1):
        level = rules.level_for(number)
        lines.append(f"<tr><td>{number}</td><td>{esc(describe_level(level))}</td></tr>")
    text = (
        f"<h3>{ce.WARN} {esc(VIOLATIONS[kind])}</h3>"
        f"<p>Группа: {esc(group.title)} · настройка наказания: "
        f"<b>{'включена' if rules.enabled else 'выключена'}</b></p>"
        "<table bordered compact><tr><th>Нарушение</th><th>Действие</th></tr>"
        + "".join(lines)
        + "</table><footer>Начиная с 5-го нарушения применяется последний уровень.</footer>"
    )
    rows = [
        [kb._btn(f"Уровень {n}", ce.WARN, callback_data=f"pr:{gid}:l:{kind}:{n}")
         for n in range(1, 5)],
        [kb._btn("Выключить наказание" if rules.enabled else "Включить наказание",
                 ce.STOP if rules.enabled else ce.BADGE,
                 callback_data=f"pr:{gid}:toggle:{kind}",
                 style="danger" if rules.enabled else "success")],
        [kb._btn("Сброс через 7 дней", ce.TIMER, callback_data=f"pr:{gid}:reset:{kind}:604800"),
         kb._btn("30 дней", ce.TIMER, callback_data=f"pr:{gid}:reset:{kind}:2592000")],
        [kb._btn("Без сброса", ce.TIMER, callback_data=f"pr:{gid}:reset:{kind}:0")],
        [kb._btn("Назад", ce.BACK, callback_data=f"pr:{gid}")],
    ]
    return text, kb._kb(rows)


async def _level_view(app: AppContext, gid: int, kind: str, number: int) -> tuple[str, object]:
    group = await app.repo.get_group(gid)
    setting = await app.repo.get_punishment_setting(gid, kind)
    rules = rules_from_setting(setting, kind)
    level = rules.level_for(number)
    text = (
        f"<h3>{ce.WARN} {esc(VIOLATIONS[kind])} · уровень {number}</h3>"
        f"<p>Группа: {esc(group.title)}</p>"
        f"<p>Текущее действие: <b>{esc(describe_level(level))}</b></p>"
        "<p>Выберите действие. Длительность и количество предупреждений "
        "настраиваются ниже.</p>"
    )
    rows = [
        [kb._btn("Удалить", ce.TRASH, callback_data=f"pr:{gid}:a:{kind}:{number}:d"),
         kb._btn("Предупреждение", ce.WARN, callback_data=f"pr:{gid}:a:{kind}:{number}:w")],
        [kb._btn("Мут", ce.MUTE, callback_data=f"pr:{gid}:a:{kind}:{number}:m"),
         kb._btn("Бан", ce.STOP, callback_data=f"pr:{gid}:a:{kind}:{number}:b", style="danger")],
        [kb._btn("Удалить + предупредить", ce.WARN, callback_data=f"pr:{gid}:a:{kind}:{number}:dw")],
        [kb._btn("Удалить + мут", ce.MUTE, callback_data=f"pr:{gid}:a:{kind}:{number}:dm"),
         kb._btn("Удалить + бан", ce.STOP, callback_data=f"pr:{gid}:a:{kind}:{number}:db",
                 style="danger")],
    ]
    if level.action in MUTE_ACTIONS:
        rows.append([kb._btn("10 мин", ce.TIMER, callback_data=f"pr:{gid}:mute:{kind}:{number}:600"),
                     kb._btn("1 час", ce.TIMER, callback_data=f"pr:{gid}:mute:{kind}:{number}:3600"),
                     kb._btn("24 часа", ce.TIMER, callback_data=f"pr:{gid}:mute:{kind}:{number}:86400")])
    if level.action in BAN_ACTIONS:
        rows.append([kb._btn("1 день", ce.TIMER, callback_data=f"pr:{gid}:ban:{kind}:{number}:86400"),
                     kb._btn("7 дней", ce.TIMER, callback_data=f"pr:{gid}:ban:{kind}:{number}:604800"),
                     kb._btn("Навсегда", ce.STOP, callback_data=f"pr:{gid}:ban:{kind}:{number}:0",
                             style="danger")])
    rows.append([kb._btn(f"Предупреждений до перехода: {level.warn_limit}", ce.WARN,
                         callback_data=f"pr:{gid}:warn:{kind}:{number}:{level.warn_limit % 5 + 1}")])
    rows.append([kb._btn("Назад", ce.BACK, callback_data=f"pr:{gid}:k:{kind}")])
    return text, kb._kb(rows)


async def _save_level(app: AppContext, gid: int, kind: str, number: int, **changes) -> Level:
    setting = await app.repo.get_punishment_setting(gid, kind)
    rules = rules_from_setting(setting, kind)
    levels = list(rules.levels)
    base = rules.level_for(number)
    while len(levels) < number:
        levels.append(base)
    old = levels[number - 1]
    new = Level(
        changes.get("action", old.action),
        int(changes.get("mute_duration", old.mute_duration)),
        int(changes.get("ban_duration", old.ban_duration)),
        int(changes.get("warn_limit", old.warn_limit)),
    )
    levels[number - 1] = new
    first = levels[0]
    await app.repo.upsert_punishment_setting(
        gid, kind, action=first.action, mute_duration=first.mute_duration,
        ban_duration=first.ban_duration, warn_limit=first.warn_limit,
        reset_interval=rules.reset_interval, enabled=rules.enabled, levels=dump_levels(levels),
    )
    return new


@router.callback_query(F.data.startswith("pr:"))
async def punishment_callback(cb: CallbackQuery, app: AppContext) -> None:
    parts = cb.data.split(":")
    try:
        gid = int(parts[1])
    except (IndexError, ValueError):
        await cb.answer("Неверная группа.", show_alert=True)
        return
    if not await _auth(cb, app, gid):
        return
    action = parts[2] if len(parts) > 2 else ""
    if action == "":
        text, markup = await overview(app, gid)
    elif action == "k" and len(parts) == 4 and parts[3] in VIOLATIONS:
        text, markup = await _kind_view(app, gid, parts[3])
    elif action == "l" and len(parts) == 5:
        kind, number = parts[3], int(parts[4])
        if kind not in VIOLATIONS or not 1 <= number <= 4:
            await cb.answer("Неизвестный уровень.", show_alert=True)
            return
        text, markup = await _level_view(app, gid, kind, number)
    elif action == "toggle" and len(parts) == 4 and parts[3] in VIOLATIONS:
        kind = parts[3]
        setting = await app.repo.get_punishment_setting(gid, kind)
        rules = rules_from_setting(setting, kind)
        level = rules.level_for(1)
        await app.repo.upsert_punishment_setting(
            gid, kind, action=level.action, mute_duration=level.mute_duration,
            ban_duration=level.ban_duration, warn_limit=level.warn_limit,
            reset_interval=rules.reset_interval, enabled=not rules.enabled,
            levels=dump_levels(list(rules.levels)),
        )
        text, markup = await _kind_view(app, gid, kind)
    elif action == "a" and len(parts) == 6:
        kind, number, code = parts[3], int(parts[4]), parts[5]
        if kind not in VIOLATIONS or not 1 <= number <= 4 or code not in ACTION_BY_CODE:
            await cb.answer("Неизвестное действие.", show_alert=True)
            return
        await _save_level(app, gid, kind, number, action=ACTION_BY_CODE[code])
        text, markup = await _level_view(app, gid, kind, number)
    elif action in {"mute", "ban", "warn"} and len(parts) == 6:
        kind, number, value = parts[3], int(parts[4]), int(parts[5])
        if kind not in VIOLATIONS or not 1 <= number <= 4:
            await cb.answer("Неверные настройки.", show_alert=True)
            return
        if action in {"mute", "ban"} and not 0 <= value <= 366 * 86400:
            await cb.answer("Недопустимая длительность.", show_alert=True)
            return
        if action == "warn" and not 1 <= value <= 20:
            await cb.answer("Недопустимое число предупреждений.", show_alert=True)
            return
        field = {"mute": "mute_duration", "ban": "ban_duration", "warn": "warn_limit"}[action]
        await _save_level(app, gid, kind, number, **{field: value})
        text, markup = await _level_view(app, gid, kind, number)
    elif action == "reset" and len(parts) == 5:
        kind, seconds = parts[3], int(parts[4])
        if kind not in VIOLATIONS or not 0 <= seconds <= 366 * 86400:
            await cb.answer("Недопустимый срок сброса.", show_alert=True)
            return
        setting = await app.repo.get_punishment_setting(gid, kind)
        rules = rules_from_setting(setting, kind)
        first = rules.level_for(1)
        await app.repo.upsert_punishment_setting(
            gid, kind, action=first.action, mute_duration=first.mute_duration,
            ban_duration=first.ban_duration, warn_limit=first.warn_limit,
            reset_interval=seconds, enabled=rules.enabled,
            levels=dump_levels(list(rules.levels)),
        )
        text, markup = await _kind_view(app, gid, kind)
    else:
        await cb.answer("Кнопка устарела.", show_alert=True)
        return
    await _edit(cb, app, text, markup)
    await cb.answer()
