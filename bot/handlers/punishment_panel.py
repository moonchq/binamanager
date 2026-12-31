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
from .. import texts
from ..context import AppContext
from ..rich import esc
from ..services.punishments import (
    BAN_ACTIONS,
    MUTE_ACTIONS,
    VIOLATIONS,
    Level,
    describe_level,
    dump_levels,
    rules_from_setting,
)
from .common import can_configure, require_group

router = Router(name="punishment_panel")
KINDS = ("mat", "nsfw", "flood", "other")
LEVEL_ACTIONS = {
    "delete_only": "d",
    "warn": "w",
    "mute": "m",
    "ban": "b",
    "delete_warn": "dw",
    "delete_mute": "dm",
    "delete_ban": "db",
}
ACTION_BY_CODE = {v: k for k, v in LEVEL_ACTIONS.items()}


async def _auth(cb: CallbackQuery, app: AppContext, gid: int) -> bool:
    if cb.message is None or cb.message.chat.type != "private":
        await cb.answer(texts.PUNISH_PRIVATE_ONLY, show_alert=True)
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


async def overview(app: AppContext, gid: int) -> tuple[str, object]:
    group = require_group(await app.repo.get_group(gid))
    rows = []
    for kind in KINDS:
        setting = await app.repo.get_punishment_setting(gid, kind)
        rules = rules_from_setting(setting, kind)
        state = texts.PUNISH_ON if rules.enabled else texts.PUNISH_OFF
        line = describe_level(rules.levels[0]) if rules.levels else texts.PUNISH_IGNORE
        rows.append((VIOLATIONS[kind], f"{state} · {line}"))
    html = texts.punish_overview(group.title, rows)
    buttons = [[kb._btn(VIOLATIONS[k], ce.WARN, callback_data=f"pr:{gid}:k:{k}")] for k in KINDS]
    buttons.append([kb._btn(texts.PUNISH_BACK, ce.BACK, callback_data=f"pa:{gid}:mod")])
    return html, kb._kb(buttons)


async def _kind_view(app: AppContext, gid: int, kind: str) -> tuple[str, object]:
    group = require_group(await app.repo.get_group(gid))
    setting = await app.repo.get_punishment_setting(gid, kind)
    rules = rules_from_setting(setting, kind)
    lines = []
    for number in range(1, max(4, len(rules.levels)) + 1):
        level = rules.level_for(number)
        lines.append(f"<tr><td>{number}</td><td>{esc(describe_level(level))}</td></tr>")
    text = texts.punish_kind_view(VIOLATIONS[kind], group.title, rules.enabled, lines)
    rows = [
        [
            kb._btn(f"{texts.PUNISH_LEVEL_BTN} {n}", ce.WARN, callback_data=f"pr:{gid}:l:{kind}:{n}")
            for n in range(1, 5)
        ],
        [
            kb._btn(
                texts.PUNISH_DISABLE if rules.enabled else texts.PUNISH_ENABLE,
                ce.STOP if rules.enabled else ce.BADGE,
                callback_data=f"pr:{gid}:toggle:{kind}",
                style="danger" if rules.enabled else "success",
            )
        ],
        [
            kb._btn(texts.PUNISH_RESET_7D, ce.TIMER, callback_data=f"pr:{gid}:reset:{kind}:604800"),
            kb._btn(texts.PUNISH_RESET_30D, ce.TIMER, callback_data=f"pr:{gid}:reset:{kind}:2592000"),
        ],
        [kb._btn(texts.PUNISH_RESET_OFF, ce.TIMER, callback_data=f"pr:{gid}:reset:{kind}:0")],
        [kb._btn(texts.PUNISH_BACK, ce.BACK, callback_data=f"pr:{gid}")],
    ]
    return text, kb._kb(rows)


async def _level_view(app: AppContext, gid: int, kind: str, number: int) -> tuple[str, object]:
    group = require_group(await app.repo.get_group(gid))
    setting = await app.repo.get_punishment_setting(gid, kind)
    rules = rules_from_setting(setting, kind)
    level = rules.level_for(number)
    text = texts.punish_level_view(VIOLATIONS[kind], group.title, number, describe_level(level))
    a = texts.PUNISH_ACTION_LABELS
    rows = [
        [
            kb._btn(a["delete_only"], ce.TRASH, callback_data=f"pr:{gid}:a:{kind}:{number}:d"),
            kb._btn(a["warn"], ce.WARN, callback_data=f"pr:{gid}:a:{kind}:{number}:w"),
        ],
        [
            kb._btn(a["mute"], ce.MUTE, callback_data=f"pr:{gid}:a:{kind}:{number}:m"),
            kb._btn(a["ban"], ce.STOP, callback_data=f"pr:{gid}:a:{kind}:{number}:b", style="danger"),
        ],
        [kb._btn(a["delete_warn"], ce.WARN, callback_data=f"pr:{gid}:a:{kind}:{number}:dw")],
        [
            kb._btn(a["delete_mute"], ce.MUTE, callback_data=f"pr:{gid}:a:{kind}:{number}:dm"),
            kb._btn(a["delete_ban"], ce.STOP, callback_data=f"pr:{gid}:a:{kind}:{number}:db", style="danger"),
        ],
    ]
    if level.action in MUTE_ACTIONS:
        labels = texts.PUNISH_MUTE_PRESETS
        rows.append(
            [
                kb._btn(labels[0], ce.TIMER, callback_data=f"pr:{gid}:mute:{kind}:{number}:600"),
                kb._btn(labels[1], ce.TIMER, callback_data=f"pr:{gid}:mute:{kind}:{number}:3600"),
                kb._btn(labels[2], ce.TIMER, callback_data=f"pr:{gid}:mute:{kind}:{number}:86400"),
            ]
        )
    if level.action in BAN_ACTIONS:
        labels = texts.PUNISH_BAN_PRESETS
        rows.append(
            [
                kb._btn(labels[0], ce.TIMER, callback_data=f"pr:{gid}:ban:{kind}:{number}:86400"),
                kb._btn(labels[1], ce.TIMER, callback_data=f"pr:{gid}:ban:{kind}:{number}:604800"),
                kb._btn(labels[2], ce.STOP, callback_data=f"pr:{gid}:ban:{kind}:{number}:0", style="danger"),
            ]
        )
    rows.append(
        [
            kb._btn(
                texts.punish_warn_limit_label(level.warn_limit),
                ce.WARN,
                callback_data=f"pr:{gid}:warn:{kind}:{number}:{level.warn_limit % 5 + 1}",
            )
        ]
    )
    rows.append([kb._btn(texts.PUNISH_BACK, ce.BACK, callback_data=f"pr:{gid}:k:{kind}")])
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
        gid,
        kind,
        action=first.action,
        mute_duration=first.mute_duration,
        ban_duration=first.ban_duration,
        warn_limit=first.warn_limit,
        reset_interval=rules.reset_interval,
        enabled=rules.enabled,
        levels=dump_levels(levels),
    )
    return new


@router.callback_query(F.data.startswith("pr:"))
async def punishment_callback(cb: CallbackQuery, app: AppContext) -> None:
    if cb.data is None:
        await cb.answer("Экран устарел. Откройте раздел заново.")
        return
    parts = cb.data.split(":")
    try:
        gid = int(parts[1])
    except (IndexError, ValueError):
        await cb.answer(texts.PUNISH_BAD_GROUP, show_alert=True)
        return
    if not await _auth(cb, app, gid):
        return
    action = parts[2] if len(parts) > 2 else ""
    if action == "":
        text, markup = await overview(app, gid)
    elif action == "k" and len(parts) == 4 and parts[3] in KINDS:
        text, markup = await _kind_view(app, gid, parts[3])
    elif action == "l" and len(parts) == 5:
        kind, number = parts[3], int(parts[4])
        if kind not in KINDS or not 1 <= number <= 4:
            await cb.answer(texts.PUNISH_BAD_LEVEL, show_alert=True)
            return
        text, markup = await _level_view(app, gid, kind, number)
    elif action == "toggle" and len(parts) == 4 and parts[3] in KINDS:
        kind = parts[3]
        setting = await app.repo.get_punishment_setting(gid, kind)
        rules = rules_from_setting(setting, kind)
        level = rules.level_for(1)
        await app.repo.upsert_punishment_setting(
            gid,
            kind,
            action=level.action,
            mute_duration=level.mute_duration,
            ban_duration=level.ban_duration,
            warn_limit=level.warn_limit,
            reset_interval=rules.reset_interval,
            enabled=not rules.enabled,
            levels=dump_levels(list(rules.levels)),
        )
        text, markup = await _kind_view(app, gid, kind)
    elif action == "a" and len(parts) == 6:
        kind, number, code = parts[3], int(parts[4]), parts[5]
        if kind not in KINDS or not 1 <= number <= 4 or code not in ACTION_BY_CODE:
            await cb.answer(texts.PUNISH_BAD_ACTION, show_alert=True)
            return
        await _save_level(app, gid, kind, number, action=ACTION_BY_CODE[code])
        text, markup = await _level_view(app, gid, kind, number)
    elif action in {"mute", "ban", "warn"} and len(parts) == 6:
        kind, number, value = parts[3], int(parts[4]), int(parts[5])
        if kind not in KINDS or not 1 <= number <= 4:
            await cb.answer(texts.PUNISH_BAD_SETTINGS, show_alert=True)
            return
        if action in {"mute", "ban"} and not 0 <= value <= 366 * 86400:
            await cb.answer(texts.PUNISH_BAD_DURATION, show_alert=True)
            return
        if action == "warn" and not 1 <= value <= 20:
            await cb.answer(texts.PUNISH_BAD_WARN_LIMIT, show_alert=True)
            return
        field = {"mute": "mute_duration", "ban": "ban_duration", "warn": "warn_limit"}[action]
        await _save_level(app, gid, kind, number, **{field: value})
        text, markup = await _level_view(app, gid, kind, number)
    elif action == "reset" and len(parts) == 5:
        kind, seconds = parts[3], int(parts[4])
        if kind not in KINDS or not 0 <= seconds <= 366 * 86400:
            await cb.answer(texts.PUNISH_BAD_RESET, show_alert=True)
            return
        setting = await app.repo.get_punishment_setting(gid, kind)
        rules = rules_from_setting(setting, kind)
        first = rules.level_for(1)
        await app.repo.upsert_punishment_setting(
            gid,
            kind,
            action=first.action,
            mute_duration=first.mute_duration,
            ban_duration=first.ban_duration,
            warn_limit=first.warn_limit,
            reset_interval=seconds,
            enabled=rules.enabled,
            levels=dump_levels(list(rules.levels)),
        )
        text, markup = await _kind_view(app, gid, kind)
    else:
        await cb.answer(texts.PUNISH_STALE_BUTTON, show_alert=True)
        return
    await _edit(cb, app, text, markup)
    await cb.answer()
