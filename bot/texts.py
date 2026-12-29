"""Тексты бота.

Rich HTML (sendRichMessage) — только «витринные» экраны: приветствие,
правила, справка, панель, статус, CAPTCHA. Всё короткое — уведомления в
группе, подтверждения, ошибки — обычный Telegram HTML. Тип выбирается
автоматически по разметке (см. rich.is_rich).

Сообщения, которые потом редактируются (панель, CAPTCHA), остаются
rich во всех состояниях."""

from __future__ import annotations

from datetime import datetime
from typing import Sequence

from . import emoji as ce
from .keyboards import (
    BTN_BUY, BTN_CONNECT, BTN_GROUPS, BTN_HELP, BTN_LOG_CHANNEL, BTN_LOG_GROUP, BTN_MULTIBOT,
    BTN_PICK_CHANNEL, BTN_PICK_GROUP, BTN_PICK_USER, BTN_PROFILE, BTN_STATUS, add_to_group_url,
)
from .models import Group, MentionLog, MentionTemplate, Resource
from .rich import esc, mention
from .services.moderation import format_duration as fmt_duration

KIND_LABEL = {"channel": "канал", "group": "группа"}


def _kind(r: Resource) -> str:
    return KIND_LABEL.get(r.kind, r.kind)


def _on(flag: bool) -> str:
    return f"{ce.BADGE} вкл" if flag else f"{ce.STOP} выкл"


def _button(url: str, label: str, style: str = "primary", icon: ce.Emoji | None = None) -> str:
    text = f"{icon} {esc(label)}" if icon else esc(label)
    return f'<tg-button type="url" style="{style}" url="{esc(url)}">{text}</tg-button>'


def _button_rows(buttons: Sequence[str]) -> str:
    return "".join(f'<tg-button-row align="center">{b}</tg-button-row>' for b in buttons)


# =====================================================================
# Обычные сообщения (короткие)
# =====================================================================
def sub_notice(user_id: int, name: str, missing: Sequence[Resource], rules_url: str) -> str:
    items = "\n".join(f"• {esc(r.title)}" for r in missing)
    return (
        f"{ce.LOCK} {mention(user_id, name)}, сообщение удалено.\n"
        f"Чтобы писать в группе, подпишитесь:\n{items}\n\n"
        f'<a href="{esc(rules_url)}">Правила</a>'
    )


VOICE_NO_KEY = ("Расшифровка голосовых не настроена на сервере: владелец бота должен указать "
                "ключ распознавания STT_API_KEY в .env (бесплатный — console.groq.com/keys).")
CONTENT_RULE = {"mat": "здесь нельзя материться", "nsfw": "контент 18+ здесь запрещён"}


def content_notice(kind: str, user_id: int, name: str) -> str:
    return f"{ce.STOP} {mention(user_id, name)}, сообщение удалено: {CONTENT_RULE[kind]}."


def voice_text(text: str) -> str:
    """Расшифровка голосового: свёрнутая цитата, раскрывается нажатием."""
    return f"{ce.MIC} <blockquote expandable>{esc(text)}</blockquote>"


def captcha_need_start(user_id: int, name: str) -> str:
    return (
        f"{ce.HAND} {mention(user_id, name)}, слишком много сообщений подряд — "
        "отправка ограничена до прохождения проверки.\n"
        "<i>Проверка проходит в личном чате с ботом, нажмите кнопку ниже.</i>"
    )


def rights_alert(group_title: str, need: Sequence[str]) -> str:
    items = "\n".join(f"• {esc(n)}" for n in need)
    return (
        f"{ce.SHIELD_ALERT} <b>Боту не хватает прав</b> в «{esc(group_title)}»:\n{items}\n\n"
        "<i>Настройки группы → Администраторы → бот.</i>"
    )


def resource_alert(group_title: str, res: Resource, error: str) -> str:
    return (
        f"{ce.WARN} <b>Не удаётся проверить подписку</b>\n"
        f"Группа «{esc(group_title)}», ресурс «{esc(res.title)}».\n"
        f"<blockquote>{esc(error)}</blockquote>\n"
        "Пока доступ не восстановлен, этот ресурс не проверяется и участников за него не блокирую.\n"
        "<i>Для канала бот должен быть администратором, для группы — участником.</i>"
    )


def group_added(owner: str | None = None) -> str:
    who = f"{owner}, нажмите" if owner else "Владелец группы, нажмите"
    return (
        f"{ce.WAVE} <b>Спасибо, что добавили!</b>\n"
        "Я проверяю обязательную подписку и защищаю чат от флуда.\n\n"
        f"<i>{who} кнопку ниже, чтобы включить защиту. Подключить группу может только её владелец.</i>"
    )


NOT_AD_DENIED = "Отметить «не реклама» может администратор группы."
NOT_AD_ANSWER = "Готово: этот бот больше не проверяется в группе."


def not_ad_done(who: str) -> str:
    return f"\n{ce.BADGE} <i>Не реклама — бот добавлен в доверенные ({esc(who)}).</i>"


CONNECT_OWNER_ONLY = "Подключить защиту может только владелец группы."
CONNECT_ASKED_OWNER = (
    f"{ce.STOP} Подключить группу может только её владелец. "
    "Бот уже в группе и попросил владельца нажать «Подключить защиту»."
)
DROP_OWNER_ONLY = "Удалить группу может только её владелец."


def drop_ask(title: str) -> str:
    return (
        f"<h4>{ce.TRASH} Удалить группу «{esc(title)}»?</h4>"
        "<p>Бот выйдет из группы. Настройки, ресурсы, ранги, банлист, мутлист, предупреждения "
        "и история будут удалены. Отменить нельзя.</p>"
    )


def group_deleted(title: str) -> str:
    return f"<p>{ce.BADGE} Группа «{esc(title)}» удалена, бот вышел из неё.</p>"


def setup_done(group: Group, need_rights: Sequence[str], in_group: bool = True) -> str:
    text = f"{ce.SHIELD_CHECK} <b>Защита подключена</b> в «{esc(group.title)}»."
    if need_rights:
        text += f"\n\n{ce.WARN} Выдайте боту права:\n" + "\n".join(f"• {esc(n)}" for n in need_rights)
    if in_group:
        text += "\n\n<i>Настройки — в личном чате с ботом.</i>"
    return text


ANONYMOUS_ADMIN = (
    "Вы пишете анонимно от имени группы, и бот не может проверить, что вы администратор.\n"
    "<i>Отключите «Анонимность» в своих правах или настройте группу из лички с ботом.</i>"
)
NOT_ADMIN = f"{ce.STOP} Это действие доступно только администраторам группы."
NOT_SETTINGS = (
    f"{ce.STOP} Настройки группы доступны только владельцу и заместителю. "
    "Ранг выдаёт владелец группы."
)
NOT_SETTINGS_SHORT = "Настройки доступны только владельцу группы и заместителю."
NO_GROUPS = (
    "Пока нет групп, где вы администратор и бот подключён.\n"
    f"<i>Нажмите «{ce.PLUS} {BTN_CONNECT}» ниже — Telegram сам добавит бота с нужными правами.</i>"
)
CANCELLED = "Отменено."
NOT_IN_INPUT = "Сначала откройте панель группы и выберите действие."
CAPTCHA_NOT_NEEDED = f"{ce.BADGE} Для этой группы проверка не требуется."
CONNECT_NOT_JOINED = "Бот не попал в группу. Попробуйте ещё раз."
TRUSTED_HIDDEN = "Пользователь скрыл аккаунт при пересылке. Выберите его кнопкой или пришлите ID."
ASK_CAPTCHA_NUMBERS = "Пришлите два числа: сообщений и секунд."
ASK_MUTE_NUMBERS = "Пришлите два числа: сообщений и минут."
CAPTCHA_RANGE_ERROR = "Допустимо: 3–50 сообщений и 3–120 секунд."
CAPTCHA_BELOW_MUTE_ERROR = "Порог CAPTCHA должен быть меньше порога мута ({threshold})."
MUTE_ABOVE_CAPTCHA_ERROR = "Порог мута должен быть больше порога CAPTCHA ({threshold}) и не больше 100."
MUTE_RANGE_ERROR = "Длительность мута: 1–43200 минут."
CAPTCHA_SAVED = f"{ce.BADGE} Порог CAPTCHA обновлён."
MUTE_SAVED = f"{ce.BADGE} Настройки мута обновлены."
HELP_ONLY_PRIVATE = "Разделы справки открываются в личке с ботом."
HELP_SECTION_MISSING = "Раздел не найден. Откройте «Разделы справки»."
HELP_SEARCH_EXPIRED = "Запрос устарел. Напишите поиск заново, например: помощь мут."
PICK_RESOURCE = (
    f"{ce.PLUS} <b>Выберите канал или группу</b> кнопкой ниже — бот получит нужные права автоматически.\n"
    "<i>Можно также прислать @username, ссылку t.me/… , ID или переслать пост из канала.</i>"
)
PICK_TRUSTED = (
    f"{ce.PERSON_ADD} <b>Выберите пользователей</b> кнопкой ниже (до 10 сразу).\n"
    "<i>Можно также прислать числовой ID или переслать сообщение пользователя.</i>"
)


PICK_LOG = (
    f"Выберите кнопкой внизу экрана: «{BTN_LOG_CHANNEL}» или «{BTN_LOG_GROUP}»."
)


def added_resource(title: str, existed: bool) -> str:
    return f"{ce.INFO} «{esc(title)}» уже в списке." if existed else f"{ce.BADGE} Добавлено: <b>{esc(title)}</b>"


def added_trusted(added: int, existed: int) -> str:
    parts = []
    if added:
        parts.append(f"{ce.BADGE} Добавлено в доверенные: <b>{added}</b>")
    if existed:
        parts.append(f"{ce.INFO} Уже были доверенными: {existed}")
    return "\n".join(parts) or "Никого не добавлено."


def error(text: str) -> str:
    return f"{ce.WARN} {esc(text)}"


def success(text: str) -> str:
    return f"{ce.BADGE} {esc(text)}"


def toggle_note(name: str, on: bool, note: str = "") -> str:
    state = "включено" if on else "выключено"
    return f"{name}: {state}{note}"


USER_FALLBACK = "пользователь"
REPORT_ALREADY_RESOLVED = "По этой жалобе уже приняли решение."
REPORT_CANNOT_PUNISH = "Этого участника наказать нельзя: ранг не ниже вашего или он администратор."
REPORT_DONE = "Готово."
AMNESTY_FOREIGN_BUTTON = "Эта кнопка не для вас."
AMNESTY_RUNNING = "Уже разбаниваю…"
AMNESTY_STARTING = "Разбаниваю…"
INLINE_DETAILS_BUTTON = "Подробнее"
PANEL_PRIVATE_ONLY = "Панель работает только в личных сообщениях."
GROUP_NOT_CONNECTED = "Группа не подключена."
NO_GROUPS_ALERT = "Нет подключённых групп. Подключите группу через «Мои группы»."
LIST_EMPTY_RESOURCES = "Список ресурсов пуст."
UNKNOWN_OPTION = "Неизвестный вариант."
CONNECT_DONE_DM = "Готово! Настройки — в личке с ботом."
GROUP_DELETED_ALERT = "Группа удалена."
SAVED = "Сохранено."
DELETED = "Удалено."
ALREADY_DELETED = "Уже удалено."
NSFW_VISION_NOTE = " (картинки — после ключа OpenAI)"


# =====================================================================
# Rich-сообщения (витринные экраны)
# =====================================================================
def welcome_generic(bot_username: str) -> str:
    return (
        f"<h3>{ce.WAVE} Привет!</h3>"
        "<p>Я помогаю администраторам групп: проверяю обязательную подписку, модерирую и защищаю чат от спама.</p>"
        "<ul>"
        "<li>В группах с обязательной подпиской писать могут только подписчики нужных каналов и групп.</li>"
        "<li>При потоке сообщений попрошу пройти короткую проверку в личке, затем выдам временный мут.</li>"
        "<li>Команды модерации работают обычными словами: <code>мут</code>, <code>бан</code>, <code>варн</code>.</li>"
        "</ul>"
        + _button_rows([_button(add_to_group_url(bot_username), "Добавить меня в группу", "success", ce.PLUS)])
        + f"<footer>Все разделы — кнопками внизу: «{BTN_GROUPS}», «{BTN_MULTIBOT}», «{BTN_PROFILE}», "
        f"«{BTN_BUY}» и «{BTN_HELP}».</footer>"
    )


def welcome_group(group: Group, resources: Sequence[Resource]) -> str:
    out = f"<h3>{ce.LIST} Правила «{esc(group.title)}»</h3>"
    if group.sub_enabled and resources:
        out += "<p>Чтобы писать в группе, подпишитесь:</p>"
        out += _button_rows([_button(r.url, f"{r.title} · {_kind(r)}", icon=ce.MEGAPHONE if r.kind == "channel" else ce.PEOPLE) for r in resources[:10]])
    else:
        out += "<p>Обязательной подписки в этой группе сейчас нет.</p>"
    if group.flood_enabled:
        out += f"<footer>{ce.SHIELD} Включена защита от флуда: при слишком частых сообщениях потребуется проверка.</footer>"
    return out


def help_private(bot_username: str, guide_url: str | None = None) -> str:
    """Краткая справка; подробности — интерактивные разделы и статья."""
    return (
        f"<h3>{ce.INFO} Кратко</h3>"
        "<p>Выберите раздел кнопкой ниже или найдите команду поиском. В справке есть примеры, "
        "ограничения и требования к рангу.</p>"
        "<table bordered compact>"
        f"<tr><td>{ce.MEGAPHONE} Подписка</td><td>писать могут только подписчики обязательных каналов и групп</td></tr>"
        f"<tr><td>{ce.SHIELD} Антифлуд</td><td>проверка CAPTCHA в личке, затем временный мут</td></tr>"
        f"<tr><td>{ce.TRASH} Антиреклама</td><td>удаляет рекламу, которую присылают боты</td></tr>"
        f"<tr><td>{ce.HAND} Модерация</td><td>мут, бан, кик, удаление, варны, доверие, списки и амнистия</td></tr>"
        f"<tr><td>{ce.PEOPLE} Ранги</td><td>владелец, заместитель, главный админ, админ, модератор</td></tr>"
        f"<tr><td>{ce.ALERT} Жалобы</td><td>участники жалуются — модераторы решают кнопкой в личке</td></tr>"
        f"<tr><td>{ce.LIST} Журнал</td><td>все действия — в отдельный канал или группу</td></tr>"
        "</table>"
        "<h4>Подсказки и поиск</h4>"
        "<p><code>мут?</code> — как пользоваться командой. <code>помощь варны</code>, <code>/help реклама</code>, "
        f"<code>search мультибот</code> или <code>?подписка</code> — поиск по справке. "
        f"В любом чате: <code>@{esc(bot_username)} бан</code>.</p>"
        + _button_rows([_button(add_to_group_url(bot_username), "Добавить в группу", "success", ce.PLUS)])
        + (
            "<footer>Откройте раздел ниже или полную справку со всеми командами.</footer>"
            if guide_url else "<footer>Откройте раздел кнопкой ниже — там примеры и ограничения.</footer>"
        )
    )


def help_menu() -> str:
    return (
        f"<h3>{ce.INFO} Разделы справки</h3>"
        "<p>Выберите тему. В каждом разделе — что делает функция, как писать команду, "
        "примеры, ограничения и кто может её использовать.</p>"
        "<footer>Для поиска напишите: <code>помощь мут</code>, <code>/help реклама</code> "
        "или <code>search luna</code>.</footer>"
    )


def help_group(bot_username: str, guide_url: str | None) -> str:
    text = (
        f"{ce.INFO} Подсказка по команде: <code>мут?</code>\n"
        f"Поиск по справке: <code>@{esc(bot_username)} мут</code>"
    )
    if guide_url:
        text += f'\n<a href="{esc(guide_url)}">Полная справка</a>'
    return text


HELP_PAGE_SIZE = 3


def help_section(section, guide_url: str | None = None) -> str:
    """Полный раздел справки: краткое описание, пункты, примеры и права.

    ``Section.items`` уже содержит команды, примеры и права для разделов
    команд; дополнительные поля выводятся, если форматтер получил раздел,
    собранный вручную без готовых пунктов."""
    out = f"<h4>{esc(section.title)}</h4>"
    if section.summary:
        out += f"<p><i>{esc(section.summary)}</i></p>"
    items = list(getattr(section, "items", ()) or ())
    if items:
        out += "<ul>" + "".join(f"<li>{item}</li>" for item in items) + "</ul>"
    rendered = " ".join(items)

    notes = [note for note in (getattr(section, "notes", ()) or ()) if note and note not in rendered]
    for note in notes:
        out += f"<p>{note}</p>"

    examples = list(getattr(section, "examples", ()) or ())
    missing_examples = [(cmd, result) for cmd, result in examples if cmd not in rendered]
    if missing_examples:
        out += "<p><b>Примеры</b></p><ul>" + "".join(
            f"<li><code>{esc(cmd)}</code> — {esc(result)}</li>" for cmd, result in missing_examples
        ) + "</ul>"

    who = getattr(section, "who", "") or ""
    if who and who not in rendered:
        out += f"<p><b>Кто может:</b> {who}</p>"
    return out


def _slice_results(query: str, sections, page: int, page_size: int) -> tuple[list, int, int]:
    total = len(sections)
    pages = max(1, (total + page_size - 1) // page_size)
    page = max(0, min(int(page or 0), pages - 1))
    return list(sections[page * page_size:(page + 1) * page_size]), page, pages


def help_results(query: str, sections, page: int = 0, page_size: int = HELP_PAGE_SIZE) -> str:
    sections = list(sections)
    if not sections:
        return (
            f"<h4>{ce.INFO} Ничего не нашлось</h4>"
            f"<p>По запросу «{esc(query)}» разделов нет. Проверьте написание или попробуйте: "
            "<code>мут</code>, <code>бан</code>, <code>реклама</code>, <code>подписка</code>, "
            "<code>капча</code>, <code>мультибот</code>, <code>luna</code>, <code>жалобы</code>.</p>"
            "<footer>Поиск понимает русские и английские слова, алиасы команд и синонимы.</footer>"
        )
    shown, page, pages = _slice_results(query, sections, page, page_size)
    out = f"<h3>{ce.LIST} Поиск: «{esc(query)}»</h3>"
    out += f"<p>Найдено разделов: <b>{len(sections)}</b>.</p>"
    out += "".join(help_section(sec) for sec in shown)
    if pages > 1:
        out += f"<footer>Страница {page + 1} из {pages}. Листайте кнопками ниже.</footer>"
    else:
        out += "<footer>Чтобы открыть другой раздел, нажмите «Разделы справки».</footer>"
    return out


def help_page_meta(total: int, page: int = 0, page_size: int = HELP_PAGE_SIZE) -> tuple[int, int]:
    pages = max(1, (total + page_size - 1) // page_size)
    return max(0, min(int(page or 0), pages - 1)), pages


# =====================================================================
# Модерация (в группе)
# =====================================================================
def mod_done(action: str, target: str, duration: str = "", reason: str = "", extra: str = "") -> str:
    lines = {
        "mute": f"{ce.MUTE} {target} замьючен {duration}.",
        "unmute": f"{ce.BADGE} {target} размьючен.",
        "ban": f"{ce.STOP} {target} забанен {duration}.",
        "unban": f"{ce.BADGE} {target} разбанен — можно вернуться в группу.",
        "kick": f"{ce.HAND} {target} исключён из группы.",
        "trust": f"{ce.SHIELD_CHECK} {target} добавлен в доверенные.",
        "untrust": f"{ce.SHIELD} {target} убран из доверенных.",
        "promote": f"{ce.PERSON_ADD} {target} теперь {extra}.",
        "demote": f"{ce.PERSON} {target} лишён ранга.",
        "lower": f"{ce.PERSON} {target} понижен до ранга «{extra}».",
    }
    text = lines[action]
    if reason:
        text += f"\n<i>Причина: {esc(reason)}</i>"
    return text


def punishment_label(minutes: int) -> str:
    """Наказание за лимит варнов: 0 — бан, иначе мут."""
    return "бан навсегда" if minutes == 0 else f"мут {fmt_duration(minutes * 60)}"


def punishment_done(minutes: int) -> str:
    return "забанен навсегда" if minutes == 0 else f"замьючен {fmt_duration(minutes * 60)}"


def warn_done(target: str, count: int, limit: int, punishment: str, reason: str = "", term: str = "") -> str:
    text = f"{ce.WARN} {target} получил предупреждение {count}/{limit}" + (f" {term}." if term else ".")
    if count < limit:
        text += f"\n<i>На {limit}-м — {punishment}.</i>"
    if reason:
        text += f"\n<i>Причина: {esc(reason)}</i>"
    return text


def warn_limit_hit(target: str, limit: int, minutes: int, reason: str = "") -> str:
    text = f"{ce.STOP} {target} {punishment_done(minutes)}: {limit}/{limit} предупреждений. Счётчик обнулён."
    if reason:
        text += f"\n<i>Причина последнего: {esc(reason)}</i>"
    return text


def unwarn_done(target: str, left: int, limit: int) -> str:
    return f"{ce.BADGE} С {target} снято предупреждение, осталось {left}/{limit}."


UNWARN_NONE = "У этого участника нет действующих предупреждений."


def _warn_until(w, now: int) -> int:
    return w.until or w.created_at + 30 * 86400  # старые записи — 30 дней


def warns_list(name: str, warns, limit: int, now: int) -> str:
    if not warns:
        return f"{ce.BADGE} У {name} нет действующих предупреждений."
    rows = "\n".join(
        f"{i}. {esc(w.reason) or '<i>без причины</i>'} · ещё {_left(_warn_until(w, now) - now)}"
        for i, w in enumerate(warns, 1)
    )
    return f"{ce.WARN} Предупреждения {name}: {len(warns)}/{limit}\n{rows}"


BANLIST_SHOW = 30


def _left(seconds: int) -> str:
    """Сколько осталось, округлённо вверх: «2 дня», «5 часов», «10 минут»."""
    for size in (86400, 3600, 60):
        if seconds >= size or size == 60:
            return fmt_duration(-(-max(seconds, 60) // size) * size)[3:]
    return ""


def _sanction_rows(items, now: int) -> list[str]:
    rows = []
    for i, b in enumerate(items[:BANLIST_SHOW], 1):
        term = "навсегда" if not b.until else f"ещё {_left(b.until - now)}"
        reason = f" — {esc(b.reason)}" if b.reason else " — <i>без причины</i>"
        rows.append(f"{i}. {mention(b.user_id, b.name or f'ID {b.user_id}')} · <code>{b.user_id}</code> · {term}{reason}")
    if len(items) > BANLIST_SHOW:
        rows.append(f"…и ещё {len(items) - BANLIST_SHOW}")
    return rows


def banlist(bans, now: int) -> str:
    if not bans:
        return f"{ce.BADGE} Банлист пуст."
    return "\n".join([f"{ce.STOP} <b>Банлист: {len(bans)}</b>", *_sanction_rows(bans, now)])


def mutelist(mutes, now: int) -> str:
    if not mutes:
        return f"{ce.BADGE} Мутлист пуст."
    return "\n".join([f"{ce.MUTE} <b>Мутлист: {len(mutes)}</b>", *_sanction_rows(mutes, now)])


def warnlist(rows, limit: int) -> str:
    if not rows:
        return f"{ce.BADGE} Ни у кого нет действующих предупреждений."
    out = [f"{ce.WARN} <b>Предупреждения: {len(rows)}</b>"]
    for i, (uid, name, count, reasons) in enumerate(rows[:BANLIST_SHOW], 1):
        why = f" — {esc('; '.join(reasons))}" if reasons else " — <i>без причины</i>"
        out.append(f"{i}. {mention(uid, name or f'ID {uid}')} · <code>{uid}</code> · {count}/{limit}{why}")
    if len(rows) > BANLIST_SHOW:
        out.append(f"…и ещё {len(rows) - BANLIST_SHOW}")
    return "\n".join(out)


# ---------- вернуть участника ----------
ADD_ALREADY = "этот участник и так в группе."
ADD_BANNED_RANK = "этот участник забанен — вернуть его может администратор и выше."


def group_link(group_title: str, link: str, who: str | None = None) -> str:
    head = f"{who}, ссылка" if who else "Ссылка"
    return f"{ce.PEOPLE} {head} на группу «{esc(group_title)}»: {esc(link)}"


def group_link_dm(group_title: str, link: str) -> str:
    return f"{ce.PEOPLE} Ссылка на группу «{esc(group_title)}»: {esc(link)}"


def group_link_sent(who: str) -> str:
    return f"{ce.BADGE} {who}, отправил ссылку вам в личку."


GROUP_LINK_NO_RIGHTS = (
    f"{ce.STOP} Не могу дать ссылку: у бота нет права «Пригласительные ссылки». "
    "Его включают в правах администратора бота."
)


def add_invite_dm(group_title: str) -> str:
    return (f"{ce.PERSON_ADD} Вас пригласили вернуться в группу «{esc(group_title)}».\n"
            "<i>Ссылка одноразовая и действует сутки.</i>")


def add_done(who: str, unbanned: bool, delivered_by: str | None) -> str:
    head = f"{ce.PERSON_ADD} {who} {'разбанен и ' if unbanned else ''}может вернуться в группу"
    if delivered_by is None:
        return head + " — приглашение отправлено ему в личку."
    return head + f": одноразовую ссылку получил {delivered_by} — перешлите её."


def add_link_for_admin(who: str, link: str) -> str:
    return (f"{ce.PERSON_ADD} Ссылка для {who} — одноразовая, действует сутки. Перешлите её:\n{link}")


def amnesty_ask(n: int, who: str) -> str:
    return (f"{ce.WARN} Разбанить всех из банлиста ({n})? Они смогут вернуться в группу.\n"
            f"<i>Подтвердить может только {who}.</i>")


def amnesty_done(n: int, failed: int, who: str) -> str:
    text = f"{ce.BADGE} Амнистия: разбанено {n}. Объявил {who}."
    if failed:
        text += f"\n<i>Не удалось разбанить: {failed}.</i>"
    return text


AMNESTY_EMPTY = "банлист пуст — разбанивать некого."
AMNESTY_CANCELLED = "Амнистия отменена."


def _quiet(m) -> str:
    """Имя без упоминания (не пингует): ссылка на профиль по @username, иначе просто имя."""
    if m.username:
        return f'<a href="https://t.me/{esc(m.username)}">{esc(m.name)}</a>'
    return esc(m.name)


def staff_list(members, titles) -> str:
    """Состав модерации. Имена не упоминают людей — никого не пингует."""
    if not members:
        return f"{ce.PEOPLE} Состав модерации пуст."
    out, current = [f"{ce.PEOPLE} <b>Состав модерации</b>"], None
    for m in members:
        if m.rank != current:
            current = m.rank
            out.append(f"\n<b>{titles[m.rank]}</b>")
        out.append(f"• {_quiet(m)}")
    return "\n".join(out)


def rank_info(name: str, title: str, can: str) -> str:
    return f"{ce.PERSON} {name}: <b>{title}</b>\n<i>{can}</i>"


RANK_CAN = {
    0: "Команды модерации недоступны. Можно пожаловаться: репорт ответом на сообщение.",
    1: "Мут до 1 дня, размут, удаление, варны, мутлист, предлист, вернуть вышедшего.",
    2: "Мут, бан, кик, удаление, варны, доверенные, банлист, вернуть забаненного; назначает модераторов.",
    3: "Все команды модерации, амнистия; назначает администраторов и модераторов. Настроек бота нет.",
    4: "Всё, что может владелец, в том числе настройки бота.",
    5: "Всё. Владелец группы не меняется.",
}

MOD_NO_TARGET = (
    "Кому? Ответьте этой командой на сообщение человека или укажите <code>@username</code> или ID."
)
MOD_UNKNOWN_USER = (
    "Не знаю такого @username: бот запоминает только тех, кто писал при нём. "
    "Ответьте командой на сообщение человека или укажите его ID."
)


def mod_rank_low(need: str) -> str:
    return f"Эта команда доступна с ранга «{need}»."


# Что нельзя сделать: «нельзя {…} участника/администратора группы», «бота нельзя {…}».
_CANT = {
    "mute": ("замутить участника", "замутить администратора группы", "Бота нельзя замутить."),
    "ban": ("забанить участника", "забанить администратора группы", "Бота нельзя забанить."),
    "kick": ("кикнуть участника", "кикнуть администратора группы", "Бота нельзя кикнуть."),
    "warn": ("дать пред участнику", "дать пред администратору группы", "Боту нельзя дать пред."),
    "promote": ("повысить участника", "", "Бота нельзя повысить."),
    "demote": ("понизить участника", "", "Бота нельзя понизить."),
    "add": ("", "", "Бот и так в группе."),
}


def mod_target_higher(action: str) -> str:
    what = _CANT.get(action, ("наказать участника",))[0]
    return f"Нельзя {what} с рангом выше вашего или таким же."


def mod_target_admin(action: str) -> str:
    return f"Нельзя {_CANT.get(action, ('', 'наказать администратора группы'))[1]}."


def mod_target_bot(action: str) -> str:
    return _CANT.get(action, ("", "", "С ботом так нельзя."))[2]


MOD_MODERATOR_LIMIT = "Модератор может мутить не дольше чем на 1 день."
MOD_OWNER_FIXED = "Владельца группы нельзя назначить или понизить."
MOD_NO_REPLY = "Ответьте этой командой на сообщение, которое нужно удалить."
MOD_FAILED = "Telegram не выполнил действие. Проверьте права бота в группе."
MOD_RANK_USAGE = (
    "Какой ранг? Цифрой или словом: 1 — модератор, 2 — админ, 3 — ст. админ, 4 — заместитель."
)
MOD_RANK_TOP = "Выше заместителя повысить нельзя."
MOD_NOT_LOWER = "Это не понижение: укажите ранг ниже нынешнего."


def mod_cant_assign(allowed: str) -> str:
    return f"Вы можете назначать только ранги ниже своего: {allowed}." if allowed else "Вы не можете назначать ранги."


def mod_bot_rights(need: str) -> str:
    return f"Боту не хватает прав в группе: {need}."


def cmd_hint(section, action: str, rank_title: str, allowed: bool) -> str:
    """Подсказка «мут?»: что делает команда, как писать, примеры, хватает ли ранга."""
    lines = [f"{ce.INFO} <b>{esc(section.title)}</b> — {esc(section.summary)}"]
    lines += [f"• {note}" for note in section.notes]
    lines.append("<b>Примеры</b>")
    lines += [f"<code>{esc(c)}</code> — {esc(r)}" for c, r in section.examples]
    lines.append(f"Кто может: {section.who}.")
    mark = ce.BADGE if allowed else ce.STOP
    lines.append(f"{mark} Ваш ранг: {rank_title}" + ("" if allowed else " — этой команды пока нет"))
    return "\n".join(lines)


# ---------- жалобы ----------
REPORT_NO_REPLY = "Ответьте командой <code>репорт</code> на сообщение, на которое жалуетесь."
REPORT_COOLDOWN = "Жалобу можно отправлять не чаще раза в минуту."
REPORT_DUPLICATE = f"{ce.BADGE} На это сообщение уже пожаловались — модераторы в курсе."
REPORT_SELF = "Нельзя пожаловаться на себя."
REPORT_NOBODY = (
    "Жалобу некому отправить: никто из модераторов не открывал личку с ботом. "
    "Она записана в журнал, если он включён."
)


def report_sent(n: int) -> str:
    return f"{ce.BADGE} Жалоба отправлена модераторам ({n}). Спасибо!"


def report_dm(r) -> str:
    text = (
        f"{ce.ALERT} <b>Жалоба</b> · {esc(r.group_title)}\n"
        f"От: {mention(r.reporter_id, r.reporter_name)}\n"
        f"На: {mention(r.target_id, r.target_name)} (ID <code>{r.target_id}</code>)\n"
    )
    if r.reason:
        text += f"Причина: {esc(r.reason)}\n"
    if r.excerpt:
        text += f"<blockquote>{esc(r.excerpt)}</blockquote>\n"
    text += f'<a href="{esc(r.link)}">Открыть сообщение</a>'
    if r.resolved:
        text += f"\n\n{r.resolved}"
    return text


REPORT_DECISIONS = {"d": "сообщение удалено", "m": "замьючен на 1 час", "b": "забанен навсегда",
                    "x": "жалоба отклонена"}


def report_resolved(decision: str, by_id: int, by_name: str) -> str:
    return f"{ce.BADGE} <b>Решение:</b> {REPORT_DECISIONS[decision]} — {mention(by_id, by_name)}"


# ---------- журнал ----------
LOG_TAGS = {
    "mute": "#мут", "unmute": "#размут", "ban": "#бан", "unban": "#разбан", "kick": "#кик", "del": "#удаление",
    "warn": "#варн", "unwarn": "#разварн", "trust": "#доверие", "untrust": "#доверие",
    "promote": "#ранг", "demote": "#ранг", "report": "#жалоба", "resolve": "#жалоба", "ad": "#реклама",
    "flood": "#антифлуд", "warn_limit": "#варн", "amnesty": "#амнистия", "add": "#возврат", "perms": "#права",
    "all": "#все", "mat": "#мат", "nsfw": "#18плюс",
}


def log_entry(kind: str, group_title: str, lines: Sequence[str]) -> str:
    head = f"{ce.LIST} <b>{LOG_TAGS.get(kind, '#' + kind)}</b> · {esc(group_title)}"
    return "\n".join([head, *[line for line in lines if line]])


def log_flood_mute(group_title: str, user_id: int, name: str, minutes: int) -> str:
    return log_entry("flood", group_title, [
        f"Кому: {mention(user_id, name)} (ID <code>{user_id}</code>)",
        f"Мут {fmt_duration(minutes * 60)} за продолжение флуда",
    ])


def log_content(kind: str, group_title: str, user_id: int, name: str, reason: str) -> str:
    what = "мат" if kind == "mat" else "18+"
    return log_entry(kind, group_title, [
        f"Кто: {mention(user_id, name)} (ID <code>{user_id}</code>)",
        f"Сообщение удалено: {what} — «{esc(reason[:80])}»",
    ])


# ---------- универсальные наказания ----------
VIOLATION_LABEL = {
    "mat": "Мат",
    "nsfw": "18+ контент",
    "flood": "Спам и флуд",
    "ad": "Реклама",
    "other": "Другое нарушение",
}


def log_punish(kind: str, group_title: str, user_id: int, name: str, label: str,
               summary: str, reason: str, number: int) -> str:
    return log_entry(kind, group_title, [
        f"Кто: {mention(user_id, name)} (ID <code>{user_id}</code>)",
        f"Нарушение: {esc(label)} · №{number}",
        f"Действие: {esc(summary)}",
        f"Причина: {esc(reason[:120])}" if reason else "",
    ])


def log_punish_error(kind: str, group_title: str, user_id: int, error: str) -> str:
    return log_entry(kind, group_title, [
        f"Кому: ID <code>{user_id}</code>",
        f"{ce.WARN} Не удалось применить наказание: {esc(error)}",
    ])


def captcha(group_title: str, question: str) -> str:
    return (
        f"<h3>{ce.SHIELD} Проверка</h3>"
        f"<p>В группе <b>{esc(group_title)}</b> от вас пришло слишком много сообщений подряд. "
        "Подтвердите, что вы человек:</p>"
        f"<h2>{esc(question)} = ?</h2>"
        "<footer>Действует 10 минут. Неверный ответ — новая задача.</footer>"
    )


CAPTCHA_SOLVED = (
    f"<h3>{ce.SHIELD_CHECK} Проверка пройдена</h3>"
    "<p>Ограничение антифлуда снято, можно снова писать в группу.</p>"
    "<footer>Если был выдан временный мут, он закончится сам в назначенное время.</footer>"
)
CAPTCHA_WRONG = f"<h3>{ce.CROSS} Неверно</h3><p>Отправил новую задачу ниже.</p>"
CAPTCHA_WRONG_FINAL = f"<h3>{ce.CROSS} Неверно</h3>"
CAPTCHA_LIMIT = f"<h3>{ce.TIMER} Слишком много попыток</h3><p>Попробуйте позже: напишите в группу, и я пришлю новую проверку.</p>"
CAPTCHA_EXPIRED = f"<h3>{ce.CLOCK} Проверка устарела</h3>"
CAPTCHA_USED = "Эта проверка уже использована."
CAPTCHA_FOREIGN = "Эта проверка выдана не вам."


def panel(group: Group, resources: Sequence[Resource]) -> str:
    spam_on = (group.flood_enabled or group.ads_enabled or group.mat_enabled
               or group.nsfw_enabled or group.voice_text_enabled)
    return (
        f"<h3>{ce.GEAR} {esc(group.title)}</h3>"
        "<table bordered compact>"
        f"<tr><td>{ce.SHIELD} Защита</td><td>{_on(spam_on)}</td></tr>"
        f"<tr><td>{ce.MEGAPHONE} Подписка</td><td>{_on(group.sub_enabled)} · {_count(len(resources))}</td></tr>"
        f"<tr><td>{ce.WARN} Антиспам</td><td>флуд {_on(group.flood_enabled)} · реклама {_on(group.ads_enabled)}</td></tr>"
        f"<tr><td>{ce.STOP} Контент</td><td>мат {_on(group.mat_enabled)} · 18+ {_on(group.nsfw_enabled)}"
        f" · голос {_on(group.voice_text_enabled)}</td></tr>"
        f"<tr><td>{ce.LIST} Журнал</td><td>{_on(bool(group.log_chat_id))}</td></tr>"
        "</table>"
        "<footer>Выберите раздел — настройки откроются здесь же.</footer>"
    )


def _count(n: int) -> str:
    if n == 0:
        return "каналов нет"
    word = "канал" if n % 10 == 1 and n % 100 != 11 else (
        "канала" if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else "каналов")
    return f"{n} {word}"


def _strength(group: Group) -> str:
    return {12: "мягко", 8: "обычно", 5: "строго"}.get(group.captcha_threshold, f"{group.captcha_threshold} сообщ.")


def flood_view(group: Group) -> str:
    return (
        f"<h4>{ce.SHIELD} Антифлуд — {_on(group.flood_enabled)}</h4>"
        "<p>Кто шлёт слишком много сообщений подряд — проходит короткую проверку в личке, "
        "а если продолжает — получает временный мут.</p>"
        f"<p>Строгость: <b>{_strength(group)}</b> (проверка с {group.captcha_threshold} сообщений "
        f"за {group.flood_window} с).</p>"
        "<footer>Мягко — для живых чатов, строго — если часто спамят.</footer>"
    )


def resources_view(group: Group, resources: Sequence[Resource]) -> str:
    """Обязательные каналы и группы: подписка на них нужна, чтобы писать."""
    head = (f"<h4>{ce.MEGAPHONE} Каналы и группы для подписки</h4>"
            "<p>Чтобы писать в группе, нужно быть подписанным на всё из списка.</p>")
    if not resources:
        return head + "<p>Пока пусто — нажмите «Добавить». Без списка писать могут все.</p>"
    rows = "".join(
        f"<tr><td>{i}</td><td>{esc(r.title)}</td><td>{_kind(r)}</td>"
        f"<td>{f'{ce.WARN} нет доступа' if r.error else ce.BADGE}</td></tr>"
        for i, r in enumerate(resources, 1)
    )
    return head + f"<table bordered striped compact><tr><th>#</th><th>Название</th><th>Тип</th><th>Доступ</th></tr>{rows}</table>"


def choose_group() -> str:
    return f"<h4>{ce.SHIELD} Ваши группы</h4><p>Выберите группу для настройки.</p>"


# ---------- /a: панель группы ----------
A_NOT_CONNECTED = (
    f"{ce.STOP} Группа не подключена. Добавьте бота администратором — "
    "защита включится сама."
)


def A_OPEN_PANEL(title: str) -> str:
    return (
        f"<h4>{ce.GEAR} {esc(title)}</h4>"
        "<p>Настройки откроются в личке — их увидите только вы.</p>"
    )


def moderation_view(group: Group) -> str:
    return (
        f"<h4>{ce.HAND} Модерация</h4>"
        "<table bordered compact>"
        f"<tr><td>{ce.WARN} Предупреждения</td><td>{group.warn_limit} → "
        f"{punishment_label(group.warn_mute_minutes)}</td></tr>"
        f"<tr><td>{ce.MUTE} Мут</td><td>от {group.mute_threshold} сообщ. · "
        f"{group.mute_minutes} мин</td></tr>"
        "</table>"
        "<footer>Команды: мут, бан, кик, варн, снять — ответом на сообщение.</footer>"
    )


def spam_view(group: Group) -> str:
    return (
        f"<h4>{ce.SHIELD} Антиспам</h4>"
        "<table bordered compact>"
        f"<tr><td>{ce.SHIELD} Флуд</td><td>{_on(group.flood_enabled)} · {_strength(group)}</td></tr>"
        f"<tr><td>{ce.TRASH} Реклама</td><td>{_on(group.ads_enabled)}</td></tr>"
        f"<tr><td>{ce.STOP} Антимат</td><td>{_on(group.mat_enabled)}</td></tr>"
        f"<tr><td>{ce.LOCK} Анти-18+</td><td>{_on(group.nsfw_enabled)}</td></tr>"
        f"<tr><td>{ce.MIC} Голосовые → текст</td><td>{_on(group.voice_text_enabled)}</td></tr>"
        "</table>"
    )


def people_view(group: Group) -> str:
    return (
        f"<h4>{ce.PEOPLE} Участники</h4>"
        "<p>Ранги задают, кто может модерировать. Доверенные не проходят проверки "
        "подписки, антифлуда и рекламы.</p>"
        "<footer>Администраторы Telegram получают доступ автоматически.</footer>"
    )


def settings_view(group: Group) -> str:
    return (
        f"<h4>{ce.GEAR} Настройки</h4>"
        "<table bordered compact>"
        f"<tr><td>{ce.MEGAPHONE} Подписка</td><td>{_on(group.sub_enabled)}</td></tr>"
        f"<tr><td>{ce.LIST} Журнал</td><td>{_on(bool(group.log_chat_id))}</td></tr>"
        "</table>"
        "<footer>Удаление группы необратимо: бот выйдет из чата.</footer>"
    )


# ---------- /me: личный кабинет ----------
def me_home(*, name: str, username: str | None, user_id: int, groups: int, owner: bool) -> str:
    who = f"@{username}" if username else "—"
    role = "владелец бота" if owner else "участник"
    return (
        f"<h3>{ce.PERSON} {esc(name)}</h3>"
        "<table bordered compact>"
        f"<tr><td>ID</td><td><code>{user_id}</code></td></tr>"
        f"<tr><td>Username</td><td>{esc(who)}</td></tr>"
        f"<tr><td>Групп с доступом</td><td>{groups}</td></tr>"
        f"<tr><td>Роль</td><td>{role}</td></tr>"
        "</table>"
        "<footer>Профиль, группы и помощь — кнопками ниже.</footer>"
    )


def me_profile(name: str, username: str | None, user_id: int, groups: int,
               registered_at: int | None, balance: int, bots: int, owner: bool) -> str:
    who = f"@{username}" if username else "—"
    registered = datetime.fromtimestamp(registered_at).strftime("%d.%m.%Y") if registered_at else "неизвестно"
    role = "владелец бота (основного)" if owner else "пользователь"
    return (
        f"<h3>{ce.PERSON} Мой профиль</h3>"
        "<table bordered compact>"
        f"<tr><td>Имя</td><td>{esc(name)}</td></tr>"
        f"<tr><td>ID</td><td><code>{user_id}</code></td></tr>"
        f"<tr><td>Username</td><td>{esc(who)}</td></tr>"
        f"<tr><td>Регистрация</td><td>{registered}</td></tr>"
        f"<tr><td>Групп с доступом</td><td>{groups}</td></tr>"
        f"<tr><td>Мультиботов</td><td>{bots}</td></tr>"
        f"<tr><td>Баланс Luna</td><td><b>{balance}</b></td></tr>"
        f"<tr><td>Роль</td><td>{role}</td></tr>"
        "</table>"
        "<footer>История платежей и транзакций доступна в разделе Luna.</footer>"
    )


def me_help(bot_username: str) -> str:
    return (
        f"<h4>{ce.INFO} Помощь</h4>"
        "<p><code>/a</code> — закрытая панель разработчика; <code>/settings</code> — настройки группы, "
        "<code>/me</code> — профиль, "
        "<code>/help</code> — справка.</p>"
        f"<footer>В группе: мут, бан, варн — ответом на сообщение. "
        f"Полная справка: @{esc(bot_username)} /help.</footer>"
    )


# ---------- Luna ----------
LUNA_LABEL = {"purchase": "Покупка", "admin_grant": "Начисление"}


def luna_home(balance: int) -> str:
    return (
        f"<h3>{ce.BADGE} Luna</h3>"
        "<p>Luna — внутренняя валюта Bina: её используют для создания и обслуживания "
        "мультиботов. Вывести или обменять Luna на деньги нельзя.</p>"
        "<table bordered compact>"
        f"<tr><td>Баланс</td><td><b>{balance}</b></td></tr>"
        "</table>"
        "<p>Пополнить баланс можно только за Telegram Stars. Выберите «Купить Luna» или откройте историю.</p>"
        "<footer>Оплата проходит через счёт Telegram; Luna зачисляются сразу после подтверждения.</footer>"
    )


def luna_buy(packs) -> str:
    rows = "".join(
        f"<tr><td>{amount} Luna</td><td>{stars} Stars</td></tr>" for amount, stars in packs
    )
    return (
        f"<h4>{ce.PLUS} Купить Luna</h4>"
        "<p>Luna — внутренняя валюта бота для создания и обслуживания мультиботов. "
        "Курс фиксирован: выберите пакет, оплата проходит через Telegram Stars.</p>"
        f"<table bordered compact><tr><th>Luna</th><th>Стоимость</th></tr>{rows}</table>"
        "<footer>Нажмите пакет — Telegram откроет счёт. Luna зачисляются сразу после оплаты; "
        "повторный платёж не удваивает баланс.</footer>"
    )


def luna_history(rows) -> str:
    if not rows:
        return (
            f"<h4>{ce.LIST} История Luna</h4>"
            "<p>Пока пусто. Здесь появятся покупки за Telegram Stars и списания за мультиботов.</p>"
        )
    lines = []
    for row in rows:
        sign = "+" if row.amount > 0 else "−"
        when = datetime.fromtimestamp(row.created_at).strftime("%d.%m %H:%M")
        label = LUNA_LABEL.get(row.kind, row.kind)
        reason = f" · {esc(row.reason)}" if row.reason else ""
        lines.append(f"<li>{when} · {label}{reason} · <b>{sign}{abs(row.amount)}</b></li>")
    return f"<h4>{ce.LIST} История Luna</h4><ul>{''.join(lines)}</ul>"


def luna_paid(amount: int, balance: int) -> str:
    return f"{ce.BADGE} +{amount} Luna. Баланс: <b>{balance}</b>."


def luna_duplicate(amount: int, balance: int) -> str:
    return f"{ce.BADGE} Платёж уже учтён. Баланс: <b>{balance}</b>."


LUNA_INVALID = "Этот платёж не относится к Luna."
LUNA_PAY_FAILED = "Не получилось выставить счёт. Попробуйте ещё раз."
LUNA_PRIVATE_ONLY = "Luna доступна в личке с ботом."
LUNA_INVOICE_SENT = "Счёт отправлен."
LUNA_STALE_BUTTON = "Кнопка устарела. Откройте раздел Luna заново."


def luna_invoice_title(amount: int) -> str:
    return f"{amount} Luna"


def luna_invoice_description(amount: int, stars: int) -> str:
    return f"Покупка {amount} Luna за {stars} Telegram Stars."


def luna_payment_reason(total_stars: int) -> str:
    return f"Telegram Stars · {total_stars}"


DELETE_PROMPT = f"<h4>{ce.TRASH} Какой ресурс удалить?</h4>"


ASK_RESOURCE = (
    f"<h4>{ce.PLUS} Новый обязательный ресурс</h4>"
    f"<p>Нажмите «{ce.MEGAPHONE} {BTN_PICK_CHANNEL}» или «{ce.PEOPLE} {BTN_PICK_GROUP}» внизу экрана.</p>"
    "<footer>Telegram сам добавит бота в выбранный чат с нужными правами.</footer>"
)
ASK_TRUSTED = (
    f"<h4>{ce.PERSON} Доверенные пользователи</h4>"
    f"<p>Нажмите «{ce.PERSON_ADD} {BTN_PICK_USER}» внизу экрана.</p>"
    "<footer>Доверенные не проходят проверку подписки, антифлуд и чистку рекламы. "
    "Администраторы группы — доверенные автоматически, но подписку проверяют и у них. "
    "Боты — только если добавить их сюда.</footer>"
)


def warns_view(group: Group) -> str:
    return (
        f"<h4>{ce.WARN} Предупреждения</h4>"
        f"<p>Сейчас: <b>{group.warn_limit}</b> предупреждения → <b>{punishment_label(group.warn_mute_minutes)}</b>.</p>"
        "<p>Модераторы выдают варн командой <code>варн</code> ответом на сообщение. Предупреждение действует "
        "30 дней, после наказания счётчик обнуляется.</p>"
        "<footer>Выберите лимит и наказание.</footer>"
    )


def journal_view(group: Group) -> str:
    state = (
        f"<p>{ce.BADGE} Включён: записи уходят в чат <code>{group.log_chat_id}</code>.</p>"
        if group.log_chat_id else f"<p>{ce.STOP} Выключен.</p>"
    )
    return (
        f"<h4>{ce.LIST} Журнал действий</h4>{state}"
        "<p>Муты, баны, кики, варны, жалобы, смена рангов, удалённая реклама и муты антифлуда — "
        "отдельными записями с хэштегами.</p>"
        f"<p>Чтобы выбрать, куда писать, нажмите «{ce.MEGAPHONE} {BTN_LOG_CHANNEL}» или "
        f"«{ce.PEOPLE} {BTN_LOG_GROUP}» внизу экрана.</p>"
        "<footer>В канале бот должен быть администратором с правом публикации.</footer>"
    )


def journal_test(group_title: str) -> str:
    return f"{ce.LIST} <b>Журнал действий</b> группы «{esc(group_title)}» подключён. Записи будут появляться здесь."


JOURNAL_SET = f"{ce.BADGE} Журнал подключён."
JOURNAL_OFF = "Журнал выключен."
JOURNAL_FAILED = "Не получилось написать в выбранный чат. Проверьте, что бот там есть и может публиковать."


def ranks_view(group: Group, members, titles) -> str:
    rows = "".join(
        f"<tr><td>{esc(m.name)}</td><td>{titles[m.rank]}</td></tr>" for m in members
    ) or "<tr><td>пока никого</td><td></td></tr>"
    return (
        f"<h4>{ce.PEOPLE} Ранги «{esc(group.title)}»</h4>"
        f"<table bordered striped compact><tr><th>Кто</th><th>Ранг</th></tr>{rows}</table>"
        "<footer>Выдать ранг: в группе ответом на сообщение — <code>повысить 1–4</code>.</footer>"
    )


def ask_captcha(group: Group) -> str:
    return (
        f"<h4>{ce.PUZZLE} Порог CAPTCHA</h4>"
        f"<p>Сейчас: <b>{group.captcha_threshold}</b> сообщений за <b>{group.flood_window}</b> секунд.</p>"
        "<p>Выберите вариант или пришлите два числа: <code>сообщений секунд</code>.</p>"
        f"<footer>3–50 сообщений, 3–120 секунд, меньше порога мута ({group.mute_threshold}).</footer>"
    )


def ask_mute(group: Group) -> str:
    return (
        f"<h4>{ce.MUTE} Мут</h4>"
        f"<p>Сейчас: от <b>{group.mute_threshold}</b> сообщений за окно → мут на <b>{group.mute_minutes}</b> мин.</p>"
        "<p>Выберите длительность или пришлите два числа: <code>сообщений минут</code>.</p>"
        f"<footer>Порог больше порога CAPTCHA ({group.captcha_threshold}), длительность 1–43200 мин.</footer>"
    )


def status(
    group: Group,
    resources: Sequence[Resource],
    need_rights: Sequence[str],
    trusted: int,
    mutes_24h: int,
    captchas_24h: int,
    ads_24h: int = 0,
) -> str:
    rights = f"{ce.BADGE} все нужные права есть" if not need_rights else f"{ce.WARN} не хватает: " + ", ".join(esc(n) for n in need_rights)
    res_rows = "".join(
        f"<li>{esc(r.title)} — {f'{ce.WARN} нет доступа для проверки' if r.error else ce.BADGE}</li>" for r in resources
    ) or "<li>нет</li>"
    return (
        f"<h3>{ce.GAUGE} Статус «{esc(group.title)}»</h3>"
        "<table bordered compact>"
        f"<tr><td>Права бота</td><td>{rights}</td></tr>"
        f"<tr><td>Обязательная подписка</td><td>{_on(group.sub_enabled)}</td></tr>"
        f"<tr><td>Антифлуд</td><td>{_on(group.flood_enabled)}</td></tr>"
        f"<tr><td>Антиреклама · бета</td><td>{_on(group.ads_enabled)}</td></tr>"
        f"<tr><td>Антимат</td><td>{_on(group.mat_enabled)}</td></tr>"
        f"<tr><td>Анти-18+</td><td>{_on(group.nsfw_enabled)}</td></tr>"
        f"<tr><td>Голосовые → текст</td><td>{_on(group.voice_text_enabled)}</td></tr>"
        f"<tr><td>Порог CAPTCHA</td><td>{group.captcha_threshold} сообщ. / {group.flood_window} с</td></tr>"
        f"<tr><td>Мут</td><td>от {group.mute_threshold} сообщ. → {group.mute_minutes} мин</td></tr>"
        f"<tr><td>Доверенных</td><td>{trusted}</td></tr>"
        f"<tr><td>CAPTCHA за 24 ч</td><td>{captchas_24h}</td></tr>"
        f"<tr><td>Мутов за 24 ч</td><td>{mutes_24h}</td></tr>"
        f"<tr><td>Рекламы удалено за 24 ч</td><td>{ads_24h}</td></tr>"
        "</table>"
        f"<h4>Обязательные ресурсы</h4><ul>{res_rows}</ul>"
    )


# ---------- пинг и резервные копии ----------
def _uptime(seconds: float) -> str:
    m = int(seconds // 60)
    d, h, m = m // 1440, m // 60 % 24, m % 60
    if d:
        return f"{d} д {h} ч"
    return f"{h} ч {m} мин" if h else f"{m} мин"


def ping(latency: float, uptime: float) -> str:
    return f"{ce.BADGE} Понг! {latency:.0f} мс · работаю {_uptime(uptime)}"


BACKUP_NO_DB = "База не в файле (DATABASE_URL) — копировать нечего."
BACKUP_PREPARING = "Готовлю копию базы…"


# ---------- описание бота (профиль и пустой чат) ----------
# «Что умеет этот бот?» в пустом чате — до 512 символов, обычный текст.
BOT_DESCRIPTION = (
    "Bina защищает группы от спама, рекламы и мата и помогает модераторам.\n\n"
    "• Обязательная подписка на канал или группу\n"
    "• CAPTCHA в личке и антифлуд\n"
    "• Мут, бан, кик и предупреждения обычными словами\n"
    "• Ранги, жалобы, журнал и списки нарушителей\n"
    "• Мультиботы для своих сообществ и валюта Luna\n\n"
    "Добавьте бота в группу администратором — защита включится сама. "
    "Подключение и настройки — в личке, раздел «Мои группы»."
)
# Строка в профиле бота и в поиске — до 120 символов.
BOT_SHORT_DESCRIPTION = "Защита групп от спама, рекламы и мата, модерация и мультиботы."


# ---------- владелец бота: сам себе ----------
SELF_NO_GROUPS = "Бот пока не подключён ни к одной группе."
SELF_ONLY_OWNER = "Это только для владельца бота."
SELF_SETUP_HINT = (
    f"{ce.INFO} В части групп у вас нет ранга для настроек (нужен заместитель). "
    "Выдайте его себе: /me → группа → «Заместитель»."
)


def self_groups(groups=()) -> str:
    items = "".join(
        f"<li><a href=\"{esc(g.invite_link)}\">{esc(g.title)}</a></li>" if g.invite_link else f"<li>{esc(g.title)}</li>"
        for g in groups
    )
    return (
        f"<h4>{ce.PERSON} Я в группах</h4>"
        "<p>В группах вы обычный участник: вас можно наказать и понизить. "
        "Здесь можно снять с себя мут, бан и предупреждения и поменять себе ранг.</p>"
        + (f"<ul>{items}</ul>" if items else "")
    )


def self_card(title: str, rank: str, muted: bool, banned: bool, warns: int, limit: int, trusted: bool) -> str:
    rows = [
        f"Ранг: <b>{esc(rank)}</b>",
        f"Мут: {'<b>да</b>' if muted else 'нет'}",
        f"Бан: {'<b>да</b>' if banned else 'нет'}",
        f"Предупреждения: {warns}/{limit}",
        f"Доверенный: {'да' if trusted else 'нет'}",
    ]
    return f"<h4>{ce.PERSON} Я в «{esc(title)}»</h4><p>" + "<br>".join(rows) + "</p>"


SELF_DONE = {
    "um": "Мут снят.", "ub": "Бан снят.", "uw": "Предупреждения сняты.",
    "tr": "Вы в доверенных.", "ut": "Вы больше не в доверенных.",
}
SELF_NOTE = "Сам себе (владелец бота)"
SELF_BTN_OPEN = "Открыть"
SELF_BTN_UNMUTE = "Снять мут"
SELF_BTN_UNBAN = "Разбан"
SELF_BTN_UNWARN = "Снять преды"
SELF_BTN_BACK_TO_GROUP = "Вернуться в группу"
SELF_BTN_OPEN_GROUP = "Открыть группу"
SELF_BTN_NO_RANK = "Без ранга"
SELF_BTN_TRUST = "В доверенные"
SELF_BTN_UNTRUST = "Убрать из доверенных"
SELF_BTN_ALL_GROUPS = "Все группы"
SELF_WARNS_CLEARED = "Все предупреждения сняты"
SELF_RANK_NONE = "нет"
SELF_RANK_UNSET = "без ранга"
ADMIN_WORD = "админ меню"
ADMIN_WORD_ALT = "админка бота"
ADMIN_BTN_REFRESH = "Обновить"
ADMIN_BTN_BACKUP = "Копия базы"
ADMIN_BTN_DEV = "Панель разработчика"


def self_rank_line(old: str, new: str | None) -> str:
    return f"Ранг: {old} → {new or SELF_RANK_NONE}"



def self_rank_done(rank: str) -> str:
    return f"Ранг: {rank}."


# ---------- права («доступ») ----------
RANK_SHORT = {1: "модератор", 2: "администратор", 3: "главный админ", 4: "заместитель", 5: "владелец"}
PERMS_HELP = ("Изменить: <code>пк бан 5</code> — бан только у владельца. "
              "Вернуть как было: <code>пк бан сброс</code>, всё сразу — <code>пк сброс</code>.\n"
              "<i>1 — модератор, 2 — администратор, 3 — главный админ, 4 — заместитель, 5 — владелец. "
              "Работает и <code>доступ</code>.</i>")
PERMS_UNKNOWN = "Не знаю такой функции. Список всех — <code>пк</code>."
PERMS_ABOVE_OWN = "Нельзя поставить ранг выше своего."


def perms_table(group_title: str, rows) -> str:
    """rows: (название, ранг, изменено ли)."""
    out = [f"{ce.LOCK} <b>Права в группе «{esc(group_title)}»</b>", ""]
    for title, rank, changed in rows:
        mark = " · <i>изменено</i>" if changed else ""
        out.append(f"{esc(title)} — {int(rank)} · {RANK_SHORT[int(rank)]}{mark}")
    out += ["", PERMS_HELP]
    return "\n".join(out)


def perms_line(title: str, rank, changed: bool) -> str:
    note = "" if not changed else " (изменено, по умолчанию другое)"
    return f"{ce.LOCK} {esc(title)} — с ранга {int(rank)} · {RANK_SHORT[int(rank)]}{note}."


def perms_set(title: str, rank) -> str:
    return f"{ce.BADGE} {esc(title)} — теперь с ранга {int(rank)} · {RANK_SHORT[int(rank)]}."


def perms_reset(title: str | None, rank=None) -> str:
    if title is None:
        return f"{ce.BADGE} Все права — снова как по умолчанию."
    return f"{ce.BADGE} {esc(title)} — снова по умолчанию: с ранга {int(rank)} · {RANK_SHORT[int(rank)]}."


def perms_locked(rank) -> str:
    return f"Это право меняет только ранг {int(rank)} · {RANK_SHORT[int(rank)]} и выше."


# ---------- /all ----------
def all_call(who: str, text: str, mentions: list[str]) -> str:
    head = f"{ce.MEGAPHONE} <b>{who} зовёт всех</b>" + (f": {esc(text)}" if text else "")
    return head + ("\n" + ", ".join(mentions) if mentions else "")


ALL_NOBODY = ("Пока некого звать: бот ещё не накопил участников этой группы "
              "(они появляются из сообщений и событий вступления).")


def all_wait(minutes: int) -> str:
    return f"Всех уже звали недавно. Ещё раз — через {minutes} мин."


ALL_OFF = "Призывы (/all) выключены в этой группе. Включить можно в панели: Призывы."
ALL_TEMPLATE_MISSING = "Шаблон не найден. Список шаблонов — в панели: Призывы → Шаблоны."
ALL_OPTOUT_ON = "Готово: массовые призывы больше не будут вас упоминать в этой группе."
ALL_OPTOUT_OFF = "Готово: массовые призывы снова могут вас упоминать в этой группе."
ALL_OPTOUT_NONE = "Сейчас вы и так не получаете массовые призывы в этой группе."


def all_coverage(known: int, total: int | None) -> str:
    """Честная индикация охвата: Telegram не отдаёт полный список участников."""
    if total is not None:
        return f"в базе {known} из {total}"
    return f"в базе {known} (полный список Telegram ботам не отдаёт)"


# ---------- панель: система призывов ----------
def _delay_label(seconds: int) -> str:
    seconds = max(0, int(seconds or 0))
    if seconds == 0:
        return "без паузы"
    if seconds % 3600 == 0:
        return f"{seconds // 3600} ч"
    if seconds % 60 == 0:
        return f"{seconds // 60} мин"
    return f"{seconds} с"


def mentions_view(group: Group, *, known: int, total: int | None, templates: int,
                  exclusions: int, optouts: int, allowed: int, rank_title: str) -> str:
    cat = ("все известные" if group.mention_category == "all"
           else f"активные за {group.mention_window_days} дн.")
    coverage = (f"{known} из {total}" if total is not None
                else f"{known} (всего в группе Telegram не сообщает)")
    return (
        f"<h4>{ce.MEGAPHONE} Система призывов</h4>"
        "<table bordered compact>"
        f"<tr><td>Призывы /all</td><td>{_on(group.mention_enabled)}</td></tr>"
        f"<tr><td>База участников</td><td>{esc(coverage)}</td></tr>"
        f"<tr><td>Категория</td><td>{esc(cat)}</td></tr>"
        f"<tr><td>Медиа в призывах</td><td>{_on(group.mention_media_enabled)}</td></tr>"
        f"<tr><td>Пауза между призывами</td><td>{_delay_label(group.mention_cooldown)}</td></tr>"
        f"<tr><td>Интервал между сообщениями</td><td>{group.mention_interval} с</td></tr>"
        f"<tr><td>Исключения</td><td>шаблоны: {templates} · чёрный список: {exclusions} · "
        f"отказы: {optouts}</td></tr>"
        f"<tr><td>Доступ</td><td>ранг «{esc(rank_title)}» и выше"
        + (f" · лично разрешено: {allowed}" if allowed else "") + "</td></tr>"
        "</table>"
        "<footer>В группе: <code>/all текст</code>, <code>/all шаблон имя</code>. "
        "Участник может отказаться: <code>/all off</code> / <code>/all on</code>.</footer>"
    )


def mentions_templates_view(group: Group, items: Sequence[MentionTemplate]) -> str:
    head = (f"<h4>{ce.LIST} Шаблоны призывов</h4>"
            "<p>Шаблон хранит заголовок, текст, эмодзи, оформление, способ упоминаний и медиа.</p>")
    if not items:
        return head + "<p>Пока нет шаблонов. Нажмите «Добавить шаблон».</p>"
    rows = "".join(
        f"<tr><td>{i}</td><td><b>{esc(t.name)}</b></td><td>{esc(t.title)}</td>"
        f"<td>{'медиа: ' + esc(t.media_kind) if t.media_kind else 'без медиа'}</td>"
        f"<td>{esc(t.layout)} · {esc(t.mention_mode)}</td></tr>"
        for i, t in enumerate(items, 1)
    )
    return head + (
        "<table bordered striped compact><tr><th>#</th><th>Имя</th><th>Заголовок</th>"
        f"<th>Медиа</th><th>Показ</th></tr>{rows}</table>"
        "<footer>Вызов в группе: <code>/all шаблон имя</code> (можно дописать текст после имени).</footer>"
    )


MENTION_TEMPLATE_PROMPT = (
    f"{ce.LIST} Пришлите шаблон одним из способов:\n"
    "<b>1)</b> одной строкой:\n"
    "<code>Название | Заголовок | Текст | auto | inline | banner</code>\n"
    "<b>2)</b> строками:\n"
    "<code>название: игра\nзаголовок: Начинаем игру!\nтекст: Все в голосовой чат\n"
    "эмодзи: (необязательно)\nрежим: auto\nпоказ: inline\nстиль: banner</code>\n"
    "<b>3)</b> медиа с такой подписью — файл сохранится в шаблоне.\n"
    "режим: auto (username, иначе ссылка) или links (всегда ссылка); "
    "показ: inline (вместе) или separate (отдельно); стиль: banner, plain, compact.\n"
    "Примеры заголовков: «Все сюда!», «Срочный сбор участников!»."
)


def mentions_exclusions_view(group: Group, exclusions: Sequence, optouts: int) -> str:
    rows = "".join(
        f"<tr><td><code>{e.user_id}</code></td><td>{esc(e.name or '—')}</td></tr>"
        for e in exclusions[:30]
    )
    table = (
        "<table bordered striped compact><tr><th>ID</th><th>Имя</th></tr>" + rows + "</table>"
        if exclusions else "<p>Ручной чёрный список пуст.</p>"
    )
    return (
        f"<h4>{ce.STOP} Исключения из призывов</h4>"
        "<table bordered compact>"
        f"<tr><td>Администраторы</td><td>{'исключаются' if group.mention_exclude_admins else 'призываются'}</td></tr>"
        f"<tr><td>Боты</td><td>{'исключаются' if group.mention_exclude_bots else 'призываются'}</td></tr>"
        f"<tr><td>Чёрный список (ручной и баны)</td><td>{'исключается' if group.mention_exclude_blacklist else 'не исключается'}</td></tr>"
        f"<tr><td>Отказавшиеся (<code>/all off</code>)</td><td>"
        f"{'не призываются' if group.mention_respect_optout else 'не учитываются'} · {optouts} чел.</td></tr>"
        "</table>" + table
    )


def mentions_allowed_view(group: Group, ids: Sequence[int], rank_title: str) -> str:
    rows = "".join(f"<tr><td><code>{uid}</code></td></tr>" for uid in ids)
    table = (
        "<table bordered striped compact><tr><th>ID администратора</th></tr>" + rows + "</table>"
        if ids else "<p>Личного списка нет — работают ранги.</p>"
    )
    return (
        f"<h4>{ce.LOCK} Кто может звать всех</h4>"
        f"<p>По умолчанию — ранг «{esc(rank_title)}» и выше. Меняется командой "
        f"<code>доступ все 1–5</code> или кнопкой ниже для отдельных администраторов.</p>"
        + table +
        "<footer>Лично разрешённые администраторы могут вызывать /all, даже если их ранг ниже.</footer>"
    )


def mentions_delays_view(group: Group) -> str:
    return (
        f"<h4>{ce.TIMER} Задержки призывов</h4>"
        "<table bordered compact>"
        f"<tr><td>Пауза между призывами</td><td>{_delay_label(group.mention_cooldown)}</td></tr>"
        f"<tr><td>Интервал между сообщениями</td><td>{group.mention_interval} с</td></tr>"
        "</table>"
        "<footer>Пауза защищает группу от спама призывами. Интервал снижает риск FloodWait "
        "при отправке нескольких сообщений в большой группе.</footer>"
    )


AL_SEND_FAILED = "Не удалось отправить призыв. Попробуйте позже."
AL_TOGGLE_ON = "Призывы включены."
AL_TOGGLE_OFF = "Призывы выключены."
AL_MEDIA_ON = "Медиа в призывах включено."
AL_MEDIA_OFF = "Медиа в призывах выключено."
AL_CATEGORY_ACTIVE = "Категория: активные за 30 дней."
AL_CATEGORY_ALL = "Категория: все известные."
AL_BAD_TEMPLATE = "Неверный шаблон."
AL_TEMPLATE_REMOVED = "Шаблон удалён."
AL_TEMPLATE_ALREADY_REMOVED = "Уже удалён."
AL_BAD_ID = "Неверный ID."
AL_EXCLUSION_PROMPT = (
    f"{ce.STOP} Пришлите ID участника, его @username или перешлите его сообщение — "
    "добавим в чёрный список призывов."
)
AL_EXCLUSION_BAD_USER = "Не понял пользователя. Пришлите числовой ID, известный @username или перешлите сообщение."
AL_EXCLUSION_ADDED = "Добавлен в чёрный список призывов."
AL_EXCLUSION_ALREADY = "Уже был в чёрном списке."
AL_EXCLUSION_REMOVED = "Убрано из чёрного списка."
AL_EXCLUSION_ALREADY_GONE = "Уже нет в списке."
AL_ALLOW_PROMPT = (
    f"{ce.LOCK} Пришлите ID администратора или его @username — разрешим ему "
    "вызывать /all, даже если его ранг ниже нужного."
)
AL_ALLOW_BAD_USER = "Не понял администратора. Пришлите числовой ID, известный @username или перешлите сообщение."
AL_ALLOW_ONLY_ADMIN = "Можно разрешить только администратору этой группы."
AL_ALLOW_ADDED = "Администратору разрешено вызывать /all."
AL_ALLOW_REMOVED = "Личное разрешение снято."
AL_BAD_DELAY = "Неверная задержка."
AL_BAD_INTERVAL = "Неверный интервал."
AL_UNKNOWN_OPTION = "Неизвестный вариант."
AL_COOLDOWN_SAVED = "Пауза сохранена."
AL_INTERVAL_SAVED = "Интервал сохранён."


def al_template_saved(name: str) -> str:
    return f"{ce.BADGE} Шаблон «{esc(name)}» сохранён."


def al_exclude_answer(label: str, excluded: bool) -> str:
    return f"{label}: {'исключаются' if excluded else 'не исключаются'}"


def mentions_history_view(group: Group, logs: Sequence[MentionLog]) -> str:
    head = f"<h4>{ce.LIST} История призывов</h4>"
    if not logs:
        return head + "<p>Призывов ещё не было.</p>"
    rows = []
    for item in logs:
        stamp = datetime.fromtimestamp(item.created_at).strftime("%d.%m %H:%M") if item.created_at else "—"
        who = esc(item.actor_name or str(item.actor_id))
        coverage = (f"{item.coverage_known}/{item.coverage_total}" if item.coverage_total is not None
                    else str(item.coverage_known))
        tpl = f" · шаблон {esc(item.template_name)}" if item.template_name else ""
        media = f" · медиа {esc(item.media_kind)}" if item.media_kind else ""
        rows.append(
            f"<tr><td>{stamp}</td><td>{who}</td><td>{item.found_count}</td>"
            f"<td>{item.sent_count}</td><td>{item.message_count}</td>"
            f"<td>{item.error_count}</td><td>{esc(coverage)}{tpl}{media}</td></tr>"
        )
    return head + (
        "<table bordered striped compact><tr><th>Когда</th><th>Кто</th><th>Найдено</th>"
        "<th>Упомянуто</th><th>Сообщений</th><th>Ошибок</th><th>Охват</th></tr>"
        + "".join(rows) + "</table>"
    )


# ---------- админ-меню владельца бота ----------
def admin_menu(stats: dict[str, int], uptime: float, memory_mb: float | None, db_mb: float | None) -> str:
    def n(key: str) -> int:
        return stats.get(key, 0)
    system = f"работаю {_uptime(uptime)}"
    if memory_mb is not None:
        system += f" · память {memory_mb:.0f} МБ"
    if db_mb is not None:
        system += f" · база {db_mb:.1f} МБ"
    rows = [
        ("Групп подключено", n("groups")),
        ("Запустили бота", n("users")),
        ("Писали в группах за 30 дней", n("active")),
    ]
    day = [
        ("Мутов", n("mod_mute") + n("mute")), ("Банов", n("mod_ban")), ("Киков", n("mod_kick")),
        ("Предупреждений", n("warns")), ("CAPTCHA", n("captcha") + n("captcha_failed")),
        ("Рекламы удалено", n("ad")),
    ]
    table = "".join(f"<tr><td>{t}</td><td>{v}</td></tr>" for t, v in rows)
    table24 = "".join(f"<tr><td>{t}</td><td>{v}</td></tr>" for t, v in day)
    return (
        f"<h4>{ce.LOCK} Владелец бота</h4>"
        f"<table bordered striped compact>{table}</table>"
        f"<p><b>За 24 часа во всех группах</b></p>"
        f"<table bordered striped compact>{table24}</table>"
        f"<footer>{system}</footer>"
    )


# =====================================================================
# Панель владельца (/a) и мультиботы
# =====================================================================
def owner_home(name: str, groups: int, bots: int, balance: int,
               stats: dict[str, int] | None = None,
               bot_username: str | None = None) -> str:
    stats = stats or {}
    target = f"@{esc(bot_username)}" if bot_username else "Bina"
    return (
        f"<h3>{ce.LOCK} Панель создателя</h3>"
        f"<p>{esc(name)}, управление ботом <b>{target}</b>.</p>"
        "<table bordered compact>"
        f"<tr><td>{ce.PEOPLE} Групп</td><td>{groups}</td></tr>"
        f"<tr><td>{ce.SHIELD} Мультиботов</td><td>{bots}</td></tr>"
        f"<tr><td>{ce.BADGE} Luna</td><td><b>{balance}</b></td></tr>"
        f"<tr><td>{ce.PERSON} Пользователей</td><td>{stats.get('users', 0)}</td></tr>"
        f"<tr><td>{ce.GAUGE} Активных за 30 дней</td><td>{stats.get('active', 0)}</td></tr>"
        f"<tr><td>Наказаний в истории</td><td>{stats.get('punishments', 0)}</td></tr>"
        f"<tr><td>Покупок Luna</td><td>{stats.get('purchases', 0)}</td></tr>"
        f"<tr><td>Оборот Luna</td><td>{stats.get('luna_turnover', 0)}</td></tr>"
        f"<tr><td>{ce.WARN} Предупреждений за 24 ч</td><td>{stats.get('warns', 0)}</td></tr>"
        "</table>"
        "<footer>Выберите раздел. Все действия выполняются сразу и сохраняются.</footer>"
    )


def _added_by(group: Group) -> str:
    if group.added_by is None:
        return "неизвестно"
    name = group.added_by_name or str(group.added_by)
    return mention(group.added_by, name)


def _bot_added_by(group: Group) -> str:
    if group.bot_added_by is None:
        return "Неизвестно"
    return mention(group.bot_added_by, group.bot_added_by_name or str(group.bot_added_by))


def owner_groups_list(groups, page: int = 0, page_size: int = 8) -> str:
    if not groups:
        return (f"<h4>{ce.PEOPLE} Группы</h4><p>Пока нет групп, где вам доступны настройки.</p>"
                "<footer>Добавьте бота в группу администратором и нажмите «Подключить группу».</footer>")
    total = len(groups)
    page = max(0, min(page, (total - 1) // page_size))
    start = page * page_size
    items = [
        f"<li>{ce.BADGE} {esc(g.title) or g.chat_id} · <code>{g.chat_id}</code>"
        f"<br>Добавил в систему: {_added_by(g)} · добавил бота в Telegram: {_bot_added_by(g)}</li>"
        for g in groups[start:start + page_size]
    ]
    return (f"<h4>{ce.PEOPLE} Группы</h4>"
            f"<ul>{''.join(items)}</ul>"
            f"<p>Страница {page + 1} из {(total + page_size - 1) // page_size} · всего {total}</p>"
            "<footer>Нажмите группу, чтобы открыть её настройки.</footer>")


def owner_group_hub(group: Group, trusted: int, bots: int, log_on: bool) -> str:
    return (
        f"<h3>{ce.GEAR} {esc(group.title)}</h3>"
        "<table bordered compact>"
        f"<tr><td>{ce.STOP} Антимат</td><td>{_on(group.mat_enabled)}</td></tr>"
        f"<tr><td>{ce.LOCK} Анти-18+</td><td>{_on(group.nsfw_enabled)}</td></tr>"
        f"<tr><td>{ce.TRASH} Антиреклама</td><td>{_on(group.ads_enabled)}</td></tr>"
        f"<tr><td>{ce.SHIELD} Антиспам</td><td>{_on(group.flood_enabled)}</td></tr>"
        f"<tr><td>{ce.PERSON} Доверенных</td><td>{trusted}</td></tr>"
        f"<tr><td>{ce.LIST} Журнал</td><td>{_on(log_on)}</td></tr>"
        f"<tr><td>{ce.PEOPLE} Ботов в группе</td><td>{bots}</td></tr>"
        f"<tr><td>{ce.PERSON} Добавил</td><td>{_added_by(group)}</td></tr>"
        f"<tr><td>Добавил бота в Telegram</td><td>{_bot_added_by(group)}</td></tr>"
        "</table>"
        "<footer>Переключайте модули и настройте наказания для каждого нарушения.</footer>"
    )


def owner_punish_overview(group: Group, rows) -> str:
    """rows: (ключ, название, описание)."""
    table = "".join(
        f"<tr><td>{esc(label)}</td><td>{esc(summary)}</td></tr>" for _, label, summary in rows
    )
    return (
        f"<h4>{ce.WARN} Система наказаний</h4>"
        f"<p>Группа «{esc(group.title)}». Настройки независимы для каждого нарушения.</p>"
        f"<table bordered striped compact><tr><th>Нарушение</th><th>Действие</th></tr>{table}</table>"
        "<footer>Нажмите нарушение, чтобы настроить уровни: 1-е, 2-е, 3-е и далее.</footer>"
    )


def owner_punish_kind(group: Group, kind: str, label: str, lines, reset_text: str) -> str:
    return (
        f"<h4>{ce.WARN} {esc(label)}</h4>"
        f"<p>Группа «{esc(group.title)}».</p>"
        f"<table bordered compact><tr><th>№</th><th>Действие</th></tr>{lines}</table>"
        f"<p>Сброс счётчика: <b>{esc(reset_text)}</b>.</p>"
        "<footer>Уровень 4 действует и для всех последующих нарушений.</footer>"
    )


def owner_punish_level(group: Group, label: str, number: int, line: str) -> str:
    return (
        f"<h4>{ce.WARN} {esc(label)} · нарушение №{number}</h4>"
        f"<p>Группа «{esc(group.title)}».</p>"
        f"<p>Сейчас: <b>{esc(line)}</b>.</p>"
        "<footer>Выберите действие. Длительность настраивается кнопками ниже.</footer>"
    )


def owner_punish_saved() -> str:
    return f"{ce.BADGE} Настройки наказаний сохранены."


# ---------- панель создателя: короткие экраны и ответы ----------
DEV_PANEL_PRIVATE_ONLY = "Панель работает только в личке с ботом."
DEV_PANEL_ONLY_OWNER = "Панель разработчика доступна только владельцу основного бота."
DEV_PANEL_CLOSED_GROUP = "Панель разработчика закрыта. Настройки группы: /settings."
OWNER_BAD_PAGE = "Неверная страница."
OWNER_SECTION_MISSING = "Раздел не найден."
OWNER_UNKNOWN_KIND = "Неизвестный тип нарушения."
OWNER_UNKNOWN_ACTION = "Неизвестное действие."
OWNER_BAD_DURATION = "Недопустимая длительность."
OWNER_BAD_WARN_LIMIT = "Недопустимое число предупреждений."
OWNER_BAD_USER = "Неверный пользователь."
OWNER_USER_NOT_FOUND = "Пользователь не найден."
OWNER_WARN_LIMIT_SAVED_PREFIX = "Предупреждений до перехода"
OWNER_BAN_SAVED = "Длительность бана сохранена."
OWNER_RESET_SAVED = "Сброс счётчика сохранён."
OWNER_SEARCH_PROMPT = (
    f"<h4>{ce.PERSON} Поиск пользователя</h4>"
    "<p>Введите Telegram ID или часть username.</p>"
)
OWNER_SEARCH_TOO_LONG = "Введите ID или username длиной до 64 символов."
OWNER_WORD = "владелец"
OWNER_WORD_ALT = "панель владельца"
OWNER_ROLE_OWNER = "Владелец"
OWNER_ROLE_UNKNOWN = "неизвестно"
OWNER_NO_USERNAME = "без username"
OWNER_RULE_OFF = "выключено"
OWNER_RULE_LADDER = "уровня · 1-е: "
OWNER_BTN_PREV = "← Назад"
OWNER_BTN_NEXT = "Далее →"
OWNER_BTN_SEARCH = "Найти по ID/username"
OWNER_BTN_BACK = "Назад"
OWNER_BTN_CANCEL = "Отмена"
OWNER_BTN_TO_USERS = "К пользователям"
OWNER_BTN_TO_PANEL = "В панель"
BACK_BTN = "Назад"
CANCEL_BTN = "Отмена"
UNKNOWN_RANK = "У этого участника нет ранга."
JOURNAL_ACTOR = "Кто: "
JOURNAL_TARGET = "Кому: "
JOURNAL_TERM = "Срок: "
JOURNAL_REASON = "Причина: "
JOURNAL_LEFT = "Осталось "
JOURNAL_RANK = "Ранг: "
JOURNAL_BAN_THEN_UNBAN = "Был забанен — разбанен"
JOURNAL_RANK_NONE = "нет"
JOURNAL_UNBANNED = "Разбанено: "
JOURNAL_FAILED = "Не удалось: "
JOURNAL_MESSAGE = "Сообщение"
MOD_REASON_REPORT = "по жалобе"
CAPTCHA_FAIL_REASON = "неверный ответ"
INVITE_GROUP_NAME = "Ссылка группы"
PERMS_RESET_JOURNAL = "Все права сброшены по умолчанию"
MB_DEFAULT_DESCRIPTION = "Персональный бот @{} для защиты групп в Bina."
MB_SHORT_DESCRIPTION = "Мультибот @{}"
JOURNAL_BOT = "Бот: "
JOURNAL_SIGN = "Признак: "
WARN_REASON_LIMIT = "лимит предупреждений"
WARN_PUNISHED = "Предупреждение"
ADS_PUNISH_OFF = "Наказание за рекламу выключено."
ADS_LINK_SEEN = "ссылка {} уже удалялась как реклама в других группах"
ADS_MARK = "пометка «реклама»"
ADS_WORDS = "рекламные слова: {}, {}"
ADS_LEADS_TO = "ведёт на {} {}: «{}»"
ADS_UNPROMPTED_TG = "сам, без запроса, ведёт на {}"
ADS_LEADS_AND_WORD = "ведёт на {} и «{}»"
ADS_UNPROMPTED_SITE = "сам, без запроса: сайт {} и «{}»"
AL_TOGGLES = {
    "al_admins": ("mention_exclude_admins", "Администраторы"),
    "al_bots": ("mention_exclude_bots", "Боты"),
    "al_black": ("mention_exclude_blacklist", "Чёрный список"),
    "al_opt": ("mention_respect_optout", "Отказы участников"),
}
AL_LOG_TEMPLATE = "Шаблон: "
AL_LOG_MEDIA = "Медиа: "
AL_LOG_FOUND = "Позвано: "
AL_LOG_SENT = "Упомянуто: "
AL_LOG_MESSAGES = "Сообщений: "
AL_LOG_ERRORS = "Ошибок: "
AL_LOG_COVERAGE = "Охват: "
AL_LOG_TEXT = "Текст: "

MODULE_SUBSCRIPTION = "Подписка"
MODULE_ANTIFLOOD = "Антифлуд"
MODULE_ANTIADS = "Антиреклама"
MODULE_NSFW = "Анти-18+"
MODULE_MAT = "Антимат"
MODULE_VOICE = "Расшифровка голосовых"


def invite_return(user_id: int) -> str:
    return f"Возврат {user_id}"


def toggle_full(name: str, on: bool) -> str:
    return f"{name}: {'включено' if on else 'выключено'}"



def owner_mute_saved(seconds: int) -> str:
    if seconds:
        return f"Мут: {_reset_label(seconds)}"
    return "Мут: навсегда"


def _reset_label(seconds: int) -> str:
    if seconds <= 0:
        return "навсегда"
    if seconds % 86400 == 0:
        return f"{seconds // 86400} дн."
    if seconds % 3600 == 0:
        return f"{seconds // 3600} ч"
    return f"{seconds // 60} мин"


def owner_reset_label(seconds: int) -> str:
    return "нет" if seconds <= 0 else _reset_label(seconds)


def owner_section_prompt(field: str, label: str) -> str:
    icons = {"mat": ce.STOP, "nsfw": ce.LOCK, "ads": ce.TRASH, "flood": ce.SHIELD}
    return (
        f"<h4>{icons.get(field, ce.GEAR)} {esc(label)}</h4>"
        "<p>Нажмите группу, чтобы включить или выключить модуль.</p>"
    )


def owner_punish_groups_prompt() -> str:
    return (
        f"<h4>{ce.WARN} Система наказаний</h4>"
        "<p>Выберите группу.</p>"
    )


def owner_trusted_prompt() -> str:
    return (
        f"<h4>{ce.PERSON_ADD} Доверенные пользователи</h4>"
        "<p>Выберите группу, чтобы добавить или убрать доверенного.</p>"
    )


def owner_journal_prompt() -> str:
    return (
        f"<h4>{ce.LIST} Журнал модерации</h4>"
        "<p>Выберите группу, чтобы подключить или отключить журнал.</p>"
    )


def owner_users_view(total: int, query: str | None, page: int, has_rows: bool) -> str:
    out = f"<h4>{ce.PEOPLE} Пользователи · {total}</h4>"
    if query:
        out += f"<p>Фильтр: <code>{esc(query)}</code></p>"
    if not has_rows:
        out += "<p>Пользователи не найдены.</p>"
    else:
        out += f"<p>Страница {page + 1} из {max(1, (total + 9) // 10)}</p>"
    return out


def owner_search_results(query: str, total: int, has_rows: bool) -> str:
    out = f"<h4>{ce.LIST} Результаты поиска · {total}</h4><p>Фильтр: <code>{esc(query)}</code></p>"
    if not has_rows:
        out += "<p>Совпадений нет.</p>"
    return out


def owner_user_detail(user_id: int, first_name: str | None, username: str | None,
                      registered: str, groups: int, balance: int, recent: Sequence[str]) -> str:
    return (
        f"<h4>{ce.PERSON} Пользователь · <code>{user_id}</code></h4>"
        f"<p>Имя: {esc(first_name or 'неизвестно')}<br>"
        f"Username: {('@' + esc(username)) if username else '—'}<br>"
        f"Регистрация: {esc(registered)}<br>"
        f"Известен в группах: {groups}<br>"
        f"Luna: {balance}</p>"
        "<h5>Последние нарушения</h5>"
        + (f"<ul>{''.join(recent)}</ul>" if recent else "<p>Записей нет.</p>")
    )


# ---------- сервисы: токены, мультиботы, ресурсы, права ----------
TOKEN_BAD_FORMAT = "Неверный формат токена. Скопируйте его из @BotFather целиком."
TOKEN_UNAUTHORIZED = "Telegram не принял токен. Проверьте, что бот не удалён и токен скопирован верно."
TOKEN_NETWORK = "Не удалось связаться с Telegram. Попробуйте ещё раз через минуту."
TOKEN_NOT_BOT = "Это не токен бота."
CIPHER_NOT_SET = "Шифрование токенов не настроено: задайте BOT_TOKEN_CIPHER_KEY в .env."
TOKEN_MAIN_CREATE = "Это токен основного бота Bina — его нельзя добавить как мультибота."
TOKEN_EXISTS_IN_BINA = "Этот токен уже добавлен в Bina."
BOT_EXISTS_IN_BINA = "Этот бот уже добавлен в Bina."
BOT_CREATE_PENDING = "Создание этого бота уже было запрошено."
BOT_DEBIT_DONE = "Списание уже выполнено — бот создаётся."
BOT_SAVE_FAILED = "Не удалось сохранить бота. Luna возвращены на баланс."
BOT_NOT_STARTED = "Не удалось запустить бота. Проверьте токен и журнал ошибок."
BOT_DELETED = "Бот удалён из Bina и остановлен."
BOT_DISABLED = "Бот выключен."
BOT_ENABLED = "Бот включён."
TOKEN_MAIN_RETOKEN = "Это токен основного бота Bina."
TOKEN_ALREADY_SET = "Этот токен уже установлен у бота."
TOKEN_APPLY_FAILED = "Не удалось применить новый токен. Оставлен прежний токен."
TOKEN_REPLACED_RUNNING = "Токен заменён. Бот перезапущен с новым токеном."
TOKEN_REPLACED_STOPPED = "Токен заменён. Бот остаётся выключенным."
BOT_NOT_FOUND = "Бот не найден."


def bot_need_balance(price: int, balance: int) -> str:
    return f"Нужно {price} Luna, а на балансе {balance}."


def bot_created_charge(username: str) -> str:
    return f"Создание бота @{username}"


def bot_refund_reason(username: str) -> str:
    return f"Возврат за бота @{username}: технический сбой"


def bot_created_not_started(username: str) -> str:
    return f"Бот @{username} создан, но не запустился. Откройте панель бота и журнал ошибок."


# ---------- сервисы: рантайм мультиботов ----------
MB_RT_MAIN_TOKEN = "Токен основного бота нельзя запускать как персонального."
MB_RT_NO_CIPHER = "Шифрование токенов не настроено."
MB_RT_LIMIT_PREFIX = "Превышен лимит одновременно запущенных ботов"
MB_RT_TOKEN_DAMAGED = "Токен бота повреждён или изменён ключ шифрования."
MB_RT_TOKEN_FINGERPRINT = "Токен бота не прошёл проверку отпечатка."
MB_RT_TOKEN_REJECTED = "Telegram отклонил токен."
MB_RT_TOKEN_UNREACHABLE = "Не удалось связаться с Telegram для проверки токена."
MB_RT_MAIN_OWNER = "Этот токен принадлежит основному боту Bina."
MB_RT_ALREADY_RUNNING = "Этот Telegram-бот уже запущен под другим профилем."
MB_RT_WEBHOOK_FAILED = "Не удалось сбросить webhook: "
MB_RT_CONTEXT_FAILED = "Ошибка создания контекста: "
MB_RT_DISPATCHER_FAILED = "Ошибка диспетчера: "
MB_RT_UNAUTHORIZED = "Telegram отклонил токен (Unauthorized). Бот остановлен."
MB_RT_FORBIDDEN = "Telegram запретил доступ (Forbidden). Бот остановлен."
MB_RT_WAIT_PREFIX = "Telegram просит подождать "
MB_RT_WAIT_SUFFIX = " с."
MB_RT_CONFLICT = "Конфликт getUpdates с активным webhook. Webhook будет сброшен перед повтором."
MB_RT_TEMP_DOWN = "временно недоступен и перезапускается: "
MB_RT_STOPPED_ERROR = "Бот остановлен из-за ошибки."
MB_RT_TEMP_DOWN_LONG = "временно недоступен: "
MB_RT_RECONNECTING = ". Продолжаю попытки подключения."
MB_RT_NOT_RUNNING = "Бот сейчас не запущен. Включите его и попробуйте снова."
MB_RT_COMMANDS_RESET = "Команды Telegram сброшены."
MB_RT_COMMANDS_UPDATED = "Команды Telegram обновлены."
MB_RT_COMMANDS_FAILED = "Telegram не принял команды: "
MB_RT_PROFILE_UPDATED = "Имя и описание бота обновлены в Telegram."
MB_RT_PROFILE_FAILED = "Telegram не принял профиль: "
MB_RT_NOTIFY_PREFIX = "Бот @"


# ---------- сервисы: обязательные ресурсы ----------
RES_ASK_IDENTIFIER = "Пришлите @username, ссылку t.me/username, ID или пересланный пост."
RES_INVITE_LINK = (
    "По пригласительной ссылке Telegram не даёт боту узнать чат. "
    "Пришлите числовой ID чата или перешлите пост из канала."
)
RES_BAD_FORMAT = "Не понял формат. Пример: @mychannel, t.me/mychannel или -1001234567890."
RES_CHAT_NOT_VISIBLE = (
    "Бот не видит этот чат. Добавьте бота в канал администратором (или в группу участником) и повторите."
)
RES_PRIVATE_CHAT = "Это личный чат, а нужен канал или группа."
RES_SAME_GROUP = "Нельзя сделать обязательной подписку на эту же группу."
RES_NEED_CHANNEL_ADMIN = (
    "Чтобы проверять подписчиков канала, бот должен быть его администратором "
    "(достаточно минимальных прав). Назначьте бота и повторите."
)
RES_NEED_GROUP_MEMBER = "Бот должен состоять в этой группе, чтобы проверять участников. Добавьте его и повторите."
RES_CANNOT_CHECK = "Telegram не даёт проверять участников этого чата: "
RES_NO_INVITE_RIGHTS = (
    "У чата нет публичного @username, а создать ссылку-приглашение бот не может. "
    "Выдайте боту право «Пригласительные ссылки» или сделайте чат публичным."
)
RES_INVITE_NAME = "Обязательная подписка"
PERM_BOT_ABSENT = "бот не состоит в группе"
PERM_MAKE_ADMIN = "сделайте бота администратором группы"
PERM_RIGHT_DELETE = "«Удаление сообщений»"
PERM_RIGHT_RESTRICT = "«Блокировка участников» (ограничение)"


# ---------- сервисы: система наказаний ----------
PUNISH_WHAT_MUTE = "мут"
PUNISH_WHAT_BAN = "бан"
GUARD_REASON_FLOOD_CONT = "продолжение флуда"
GUARD_REASON_FLOOD = "антифлуд"
GUARD_REASON_VIDEO = "видео"
GUARD_REASON_IMAGE = "картинка"
GUARD_REASON_STICKER = "стикеры"
MENTIONS_TEMPLATE_EMPTY = "Пришлите описание шаблона."
MENTIONS_TEMPLATE_BAD_LINE = "Не понял строку шаблона. Формат: «название: …», «заголовок: …», «текст: …»."
MENTIONS_TEMPLATE_FORMAT = ("Формат: Название | Заголовок | Текст | эмодзи | режим (auto/links) | "
                            "показ (inline/separate) | стиль (banner/plain/compact)")
MENTIONS_TEMPLATE_NO_NAME = "Нужно название шаблона (по нему вызывать: /all шаблон имя)."
MENTIONS_TEMPLATE_BAD_NAME = "В названии шаблона не должно быть «|» и «:»."
MENTIONS_TEMPLATE_NO_TITLE = "Нужен заголовок шаблона."
MENTIONS_TEMPLATE_LONG_TITLE = "Заголовок шаблона — до 200 символов."
MENTIONS_TEMPLATE_LONG_BODY = "Текст шаблона — до 4000 символов."
MENTIONS_TEMPLATE_BAD_MODE = "Режим упоминаний: auto (username, иначе ссылка) или links (всегда ссылка)."
MENTIONS_TEMPLATE_BAD_LAYOUT = "Показ упоминаний: inline (вместе) или separate (отдельно)."
MENTIONS_TEMPLATE_BAD_STYLE = "Стиль: banner, plain или compact."
MENTIONS_TEMPLATE_DEFAULT_TITLE = "Призыв"
PUNISH_REASON_DELETE_FAILED = "не удалось удалить сообщение — проверьте право бота «Удаление сообщений»"
PUNISH_REASON_MUTE_FAILED = "Telegram не выполнил мут — проверьте права бота"
PUNISH_REASON_BAN_FAILED = "Telegram не выполнил бан — проверьте права бота"
PUNISH_REASON_NO_RESTRICT = ": у бота нет права «Блокировка участников» (настройки группы → Администраторы → бот)"
PUNISH_CANNOT_GIVE = "нельзя выдать "


# ---------- панель наказаний (pr:*) ----------
PUNISH_PRIVATE_ONLY = "Настройки наказаний доступны в личной панели."
PUNISH_BAD_GROUP = "Неверная группа."
PUNISH_BAD_LEVEL = "Неизвестный уровень."
PUNISH_BAD_ACTION = "Неизвестное действие."
PUNISH_BAD_SETTINGS = "Неверные настройки."
PUNISH_BAD_DURATION = "Недопустимая длительность."
PUNISH_BAD_WARN_LIMIT = "Недопустимое число предупреждений."
PUNISH_BAD_RESET = "Недопустимый срок сброса."
PUNISH_STALE_BUTTON = "Кнопка устарела."
PUNISH_ON = "вкл"
PUNISH_OFF = "выкл"
PUNISH_IGNORE = "игнорировать"
PUNISH_ENABLED = "включена"
PUNISH_DISABLED = "выключена"
PUNISH_BACK = "Назад"
PUNISH_LEVEL_BTN = "Уровень"
PUNISH_ENABLE = "Включить наказание"
PUNISH_DISABLE = "Выключить наказание"
PUNISH_RESET_7D = "Сброс через 7 дней"
PUNISH_RESET_30D = "30 дней"
PUNISH_RESET_OFF = "Без сброса"
PUNISH_ACTION_LABELS = {
    "delete_only": "Удалить",
    "warn": "Предупреждение",
    "mute": "Мут",
    "ban": "Бан",
    "delete_warn": "Удалить + предупредить",
    "delete_mute": "Удалить + мут",
    "delete_ban": "Удалить + бан",
}
PUNISH_MUTE_PRESETS = ("10 мин", "1 час", "24 часа")
PUNISH_BAN_PRESETS = ("1 день", "7 дней", "Навсегда")


def punish_overview(title: str, rows) -> str:
    return (
        f"<h3>{ce.WARN} Наказания · {esc(title)}</h3>"
        "<p>Обнаружение настраивается в разделах модерации. Здесь задаются "
        "действие и эскалация по повторным нарушениям.</p>"
        "<table bordered compact><tr><th>Категория</th><th>Правило</th></tr>"
        + "".join(f"<tr><td>{esc(label)}</td><td>{esc(rule)}</td></tr>" for label, rule in rows)
        + "</table><footer>Выберите категорию, чтобы изменить уровни и действие.</footer>"
    )


def punish_kind_view(title: str, group_title: str, enabled: bool, lines) -> str:
    state = PUNISH_ENABLED if enabled else PUNISH_DISABLED
    return (
        f"<h3>{ce.WARN} {esc(title)}</h3>"
        f"<p>Группа: {esc(group_title)} · настройка наказания: <b>{state}</b></p>"
        "<table bordered compact><tr><th>Нарушение</th><th>Действие</th></tr>"
        + "".join(lines)
        + "</table><footer>Начиная с 5-го нарушения применяется последний уровень.</footer>"
    )


def punish_level_view(title: str, group_title: str, number: int, action: str) -> str:
    return (
        f"<h3>{ce.WARN} {esc(title)} · уровень {number}</h3>"
        f"<p>Группа: {esc(group_title)}</p>"
        f"<p>Текущее действие: <b>{esc(action)}</b></p>"
        "<p>Выберите действие. Длительность и количество предупреждений "
        "настраиваются ниже.</p>"
    )


def punish_warn_limit_label(limit: int) -> str:
    return f"Предупреждений до перехода: {limit}"


_RUNTIME_LABEL = {
    "running": "работает", "stopped": "остановлен", "starting": "запускается",
    "restarting": "перезапускается", "error": "ошибка",
}


def runtime_label(bot) -> str:
    if not getattr(bot, "is_active", True):
        return "выключен"
    return _RUNTIME_LABEL.get(getattr(bot, "runtime_status", "stopped") or "stopped", "остановлен")


def my_bots(balance: int, bots, price: int, group_counts: dict[int, int] | None = None,
            *, query: str | None = None, page: int = 0, pages: int = 1,
            total: int | None = None) -> str:
    counts = group_counts or {}
    shown_total = len(bots) if total is None else total
    if not bots and not query:
        return (
            f"<h3>{ce.SHIELD} Мультиботы</h3>"
            f"<p>Пока нет персональных ботов.</p>"
            f"<p>Создание одного бота стоит <b>{price} Luna</b>. Баланс: <b>{balance}</b>.</p>"
            "<p>Нажмите «Создать бота» — откроется @BotFather. Готовый токен "
            "добавьте кнопкой «Добавить бота».</p>"
            "<footer>Бот получит свой токен, группы и отдельную панель управления.</footer>"
        )
    if not bots:
        return (
            f"<h3>{ce.SHIELD} Мультиботы</h3>"
            f"<p>По запросу «{esc(query or '')}» ботов не найдено.</p>"
            f"<p>Баланс: <b>{balance}</b> · создание нового бота: <b>{price} Luna</b>.</p>"
            "<footer>Измените запрос или сбросьте поиск кнопкой «Сбросить поиск».</footer>"
        )
    items = "".join(
        f"<li>{ce.BADGE if (b.is_active and (b.runtime_status or 'stopped') == 'running') else ce.STOP} "
        f"<b>@{esc(b.bot_username)}</b> · {esc(b.bot_name)}"
        f" · групп: {counts.get(b.id, 0)}"
        f" · статус: {esc(runtime_label(b))}</li>"
        for b in bots
    )
    filter_line = f"<p>Поиск: <code>{esc(query)}</code> · найдено: {shown_total}.</p>" if query else ""
    page_line = f"<p>Страница {page + 1} из {max(1, pages)}.</p>" if pages > 1 else ""
    return (
        f"<h3>{ce.SHIELD} Мультиботы</h3>"
        f"<p>Баланс: <b>{balance}</b> · создание нового бота: <b>{price} Luna</b>.</p>"
        f"{filter_line}{page_line}"
        f"<ul>{items}</ul>"
        "<footer>Нажмите @username, чтобы открыть панель бота.</footer>"
    )


def owner_stats(stats: dict[str, int], uptime: float, memory_mb: float | None,
                db_mb: float | None, bot_username: str | None = None) -> str:
    def n(key: str) -> int:
        return stats.get(key, 0)

    system = f"работаю {_uptime(uptime)}"
    if memory_mb is not None:
        system += f" · память {memory_mb:.0f} МБ"
    if db_mb is not None:
        system += f" · база {db_mb:.1f} МБ"
    target = f"@{esc(bot_username)}" if bot_username else "Bina"
    rows = [
        ("Групп подключено", n("groups")),
        ("Пользователей", n("users")),
        ("Мультиботов", n("bots")),
        ("Писали за 30 дней", n("active")),
        ("Наказаний всего", n("punishments")),
        ("Покупок Luna", n("purchases")),
        ("Оборот Luna", n("luna_turnover")),
        ("Предупреждений за 24 ч", n("warns")),
    ]
    day = [
        ("Мутов", n("mod_mute") + n("mute")),
        ("Банов", n("mod_ban")),
        ("Киков", n("mod_kick")),
        ("Рекламы удалено", n("ad")),
        ("CAPTCHA", n("captcha") + n("captcha_failed")),
    ]
    table = "".join(f"<tr><td>{t}</td><td>{v}</td></tr>" for t, v in rows)
    table24 = "".join(f"<tr><td>{t}</td><td>{v}</td></tr>" for t, v in day)
    return (
        f"<h4>{ce.GAUGE} Статистика {target}</h4>"
        f"<table bordered striped compact>{table}</table>"
        f"<p><b>За 24 часа</b></p>"
        f"<table bordered striped compact>{table24}</table>"
        f"<footer>{system}</footer>"
    )


def bot_create_instruction(price: int, balance: int) -> str:
    return (
        f"<h3>{ce.PLUS} Создание персонального бота</h3>"
        "<ol>"
        "<li>Откройте в Telegram <b>@BotFather</b>.</li>"
        "<li>Отправьте <code>/newbot</code> и придумайте имя и username.</li>"
        "<li>BotFather пришлёт токен вида <code>123456789:AA…</code>.</li>"
        "<li>Вернитесь сюда и нажмите «Добавить созданного бота».</li>"
        "<li>Пришлите токен — я проверю его через getMe и покажу подтверждение.</li>"
        "</ol>"
        f"<p>Стоимость: <b>{price} Luna</b>. Баланс: <b>{balance}</b>. "
        "Списание произойдёт только после проверки и подтверждения.</p>"
        "<footer>Токен хранится в зашифрованном виде и больше никому не показывается.</footer>"
    )


def bot_token_checking() -> str:
    return f"{ce.CLOCK} Проверяю токен через Telegram…"


def bot_token_invalid(error: str) -> str:
    return f"{ce.WARN} {esc(error)}\nПришлите другой токен или нажмите «Отмена»."


def bot_confirm(info, price: int, balance: int, description: str | None = None) -> str:
    desc = f"<p>Описание: {esc(description)}</p>" if description else ""
    return (
        f"<h3>{ce.BADGE} Токен принят</h3>"
        "<table bordered compact>"
        f"<tr><td>Бот</td><td><b>@{esc(info.username)}</b></td></tr>"
        f"<tr><td>Имя</td><td>{esc(info.name)}</td></tr>"
        f"<tr><td>ID</td><td><code>{info.id}</code></td></tr>"
        f"<tr><td>Стоимость</td><td><b>{price} Luna</b></td></tr>"
        f"<tr><td>Баланс</td><td>{balance}</td></tr>"
        "</table>"
        f"{desc}"
        "<footer>Подтвердите создание — Luna спишутся один раз.</footer>"
    )


def bot_created(info, balance: int, price: int) -> str:
    return (
        f"<h3>{ce.BADGE} Бот создан</h3>"
        f"<p><b>@{esc(info.username)}</b> добавлен в Bina. Списано {price} Luna, баланс: <b>{balance}</b>.</p>"
        "<footer>Добавьте бота в группу кнопкой ниже и настройте его в разделе «Мультибот».</footer>"
    )


def bot_create_error(error: str, balance: int) -> str:
    return f"{ce.WARN} {esc(error)}\nБаланс: <b>{balance}</b>."


def bot_panel(bot, groups: int, price: int) -> str:
    status = f"{ce.BADGE if bot.is_active else ce.STOP} {runtime_label(bot)}"
    desc = f"<tr><td>Описание</td><td>{esc(bot.description)}</td></tr>" if bot.description else ""
    err = (f"<p>{ce.WARN} Последняя ошибка: <code>{esc((bot.last_error or '')[:300])}</code></p>"
           if getattr(bot, "last_error", None) else "")
    return (
        f"<h3>{ce.SHIELD} @{esc(bot.bot_username)}</h3>"
        "<table bordered compact>"
        f"<tr><td>Имя</td><td>{esc(bot.bot_name)}</td></tr>"
        f"<tr><td>Состояние</td><td>{status}</td></tr>"
        f"<tr><td>Групп</td><td>{groups}</td></tr>"
        f"<tr><td>Запусков после сбоев</td><td>{getattr(bot, 'restart_count', 0) or 0}</td></tr>"
        f"{desc}"
        "</table>"
        f"{err}"
        "<footer>Токен скрыт. Действия применяются сразу.</footer>"
    )


def bot_groups_view(bot, groups) -> str:
    if not groups:
        body = "<p>Бот пока не добавлен ни в одну группу.</p>"
    else:
        body = "<ul>" + "".join(
            f"<li>{esc(g.group_title) or g.group_id}"
            f"{' · <i>ошибка: ' + esc(getattr(g, 'last_error', None)) + '</i>' if getattr(g, 'last_error', None) else ''}</li>"
            for g in groups
        ) + "</ul>"
    return (f"<h4>{ce.PEOPLE} Группы @{esc(bot.bot_username)}</h4>{body}"
            "<footer>Добавьте бота в группу кнопкой ниже — защита включится сама.</footer>")


def bot_delete_ask(bot) -> str:
    return (
        f"<h4>{ce.TRASH} Удалить бота @{esc(bot.bot_username)}?</h4>"
        "<p>Бот будет остановлен и удалён из Bina. Его группы перестанут защищаться. "
        "Luna за создание не возвращаются.</p>"
    )


def bot_deleted(username: str) -> str:
    return f"{ce.BADGE} Бот @{esc(username)} удалён."


# ---------- мультиботы: короткие сообщения ----------
MB_PRIVATE_ONLY = "Мультиботы доступны в личке с ботом."
MB_NOT_FOUND = "Бот не найден."
MB_BAD_PAGE = "Неверная страница."
MB_SEARCH_PROMPT = (
    f"<h4>{ce.LIST} Поиск мультиботов</h4>"
    "<p>Пришлите часть @username, имени или ID бота. Поиск идёт только по вашим ботам.</p>"
)
MB_SEARCH_TOKEN_BLOCKED = "В поиске нельзя отправлять токены."
MB_SEARCH_CANCELLED = "Поиск отменён."
MB_SEARCH_TOO_LONG = "Запрос слишком длинный (до 64 символов)."
MB_CREATION_CANCELLED = "Создание отменено."
MB_TOKEN_SEND_PROMPT = "Пришлите токен текстом или нажмите «Отмена»."
MB_TOKEN_MISSING_CREATE = "Токен не найден. Начните создание заново."
MB_TOKEN_MISSING_RETOKEN = "Токен не найден. Начните смену заново."
MB_CREATE_CHECKING = "Проверяю и создаю…"
MB_RETOKEN_CHECKING = "Проверяю и заменяю…"
MB_CANCEL_ANSWER = "Отменено."
MB_MANAGER_UNAVAILABLE = "Менеджер мультиботов недоступен."
MB_GROUP_REMOVED = "Группа убрана из списка."
MB_GROUP_ALREADY_REMOVED = "Группа уже убрана."
MB_DELETE_FAILED = "Не удалось удалить бота."
MB_DELETED = "Бот удалён."
MB_NO_CIPHER = "Шифрование токенов не настроено."
MB_TOKEN_MAIN_CREATE = "Это токен основного бота Bina — добавьте токен нового бота."
MB_TOKEN_MAIN_RETOKEN = "Это токен основного бота Bina."
MB_TOKEN_EXISTS = "Этот бот уже добавлен в Bina."
MB_TOKEN_OTHER_BOT = "Этот токен уже добавлен к другому боту."
MB_INSUFFICIENT_HINT = "Пополните баланс и попробуйте снова."


def mb_need_balance(price: int, balance: int) -> str:
    return f"Нужно {price} Luna, на балансе {balance}."


def bot_token_wait() -> str:
    return (
        f"<h3>{ce.CLOCK} Добавление бота</h3>"
        "<p>Пришлите токен от @BotFather одним сообщением. Я проверю его через "
        "<code>getMe</code>, не показывая токен в чате.</p>"
        "<footer>Сообщение с токеном будет удалено автоматически.</footer>"
    )


def bot_retoken_wait(bot) -> str:
    return (
        f"<h3>{ce.CLOCK} Смена токена @{esc(bot.bot_username)}</h3>"
        "<p>Пришлите новый токен от @BotFather. Текущий бот будет остановлен, "
        "новый токен проверен через <code>getMe</code> и сохранён только после подтверждения.</p>"
        "<footer>Сообщение с токеном будет удалено автоматически.</footer>"
    )


def bot_retoken_confirm(bot, info, active: bool) -> str:
    state = "Будет перезапущен с новым токеном." if active else "Бот выключен — новый токен сохранится без запуска."
    return (
        f"<h4>{ce.BADGE} Новый токен для @{esc(bot.bot_username)}</h4>"
        "<table bordered compact>"
        f"<tr><td>Новый бот</td><td><b>@{esc(info.username)}</b></td></tr>"
        f"<tr><td>Имя</td><td>{esc(info.name)}</td></tr>"
        f"<tr><td>ID</td><td><code>{info.id}</code></td></tr>"
        "</table>"
        f"<p>{esc(state)}</p>"
        "<footer>Подтвердите замену токена.</footer>"
    )


def bot_settings_view(bot) -> str:
    return (
        f"<h4>{ce.GEAR} Настройки @{esc(bot.bot_username)}</h4>"
        "<table bordered compact>"
        f"<tr><td>Включён</td><td>{_on(bool(bot.is_active))}</td></tr>"
        f"<tr><td>Рантайм</td><td>{esc(runtime_label(bot))}</td></tr>"
        f"<tr><td>Последний запуск</td><td>{_dt(getattr(bot, 'last_started_at', 0) or 0)}</td></tr>"
        "</table>"
        "<p>Смена токена останавливает бота, проверяет новый токен и перезапускает его. "
        "Удаление необратимо.</p>"
        "<footer>Токен никогда не показывается в сообщениях и журналах.</footer>"
    )


def bot_commands_view(bot, commands) -> str:
    lines = "".join(
        f"<tr><td>/{esc(getattr(c, 'command', ''))}</td><td>{esc(getattr(c, 'description', ''))}</td></tr>"
        for c in commands
    ) or '<tr><td colspan="2">Команды не заданы</td></tr>'
    return (
        f"<h4>{ce.LIST} Команды @{esc(bot.bot_username)}</h4>"
        "<p>Меню команд (setMyCommands) для личных чатов и групп. "
        "Служебные команды разработчика не публикуются.</p>"
        f"<table bordered striped compact><tr><th>Команда</th><th>Описание</th></tr>{lines}</table>"
        "<footer>Кнопки ниже вызывают Telegram Bot API для запущенного бота.</footer>"
    )


def bot_profile_view(bot, profile: dict | None) -> str:
    if profile:
        body = (
            "<table bordered compact>"
            f"<tr><td>Имя</td><td>{esc(profile.get('name') or '—')}</td></tr>"
            f"<tr><td>Описание</td><td>{esc(profile.get('description') or '—')}</td></tr>"
            f"<tr><td>Короткое описание</td><td>{esc(profile.get('short_description') or '—')}</td></tr>"
            "</table>"
        )
        note = "<p>Данные получены через getMyName / getMyDescription / getMyShortDescription.</p>"
    else:
        body = (
            "<table bordered compact>"
            f"<tr><td>Имя</td><td>{esc(bot.bot_name)}</td></tr>"
            f"<tr><td>Описание</td><td>{esc(bot.description or '—')}</td></tr>"
            "</table>"
        )
        note = "<p>Бот не запущен: показаны сохранённые в Bina данные.</p>"
    return (
        f"<h4>{ce.PERSON} Профиль @{esc(bot.bot_username)}</h4>{body}{note}"
        "<footer>Telegram Bot API: setMyName, setMyDescription, setMyShortDescription.</footer>"
    )


def bot_stats_view(bot, groups: int, errors: int) -> str:
    return (
        f"<h4>{ce.GAUGE} Статистика @{esc(bot.bot_username)}</h4>"
        "<table bordered compact>"
        f"<tr><td>Telegram ID</td><td><code>{bot.telegram_bot_id}</code></td></tr>"
        f"<tr><td>Владелец</td><td>{mention(bot.owner_id, str(bot.owner_id))}</td></tr>"
        f"<tr><td>Создан</td><td>{_dt(bot.created_at)}</td></tr>"
        f"<tr><td>Состояние</td><td>{esc(runtime_label(bot))}</td></tr>"
        f"<tr><td>Групп</td><td>{groups}</td></tr>"
        f"<tr><td>Ошибок в журнале</td><td>{errors}</td></tr>"
        f"<tr><td>Перезапусков</td><td>{getattr(bot, 'restart_count', 0) or 0}</td></tr>"
        "</table>"
        "<footer>Данные изолированы владельцем бота.</footer>"
    )


def bot_errors_view(bot, errors) -> str:
    if not errors:
        body = "<p>Ошибок пока нет.</p>"
    else:
        body = "<ul>" + "".join(
            f"<li><b>{_dt(e.created_at)}</b> · <code>{esc((e.error or '')[:300])}</code></li>"
            for e in errors
        ) + "</ul>"
    return (
        f"<h4>{ce.WARN} Журнал ошибок @{esc(bot.bot_username)}</h4>{body}"
        "<footer>Токены и секреты не записываются. Показаны последние записи.</footer>"
    )


def economy_view(balance: int, price: int, txs) -> str:
    rows = "".join(
        f"<tr><td>{_dt(tx.created_at)}</td><td>{esc(tx.kind)}</td>"
        f"<td>{'+' if tx.amount > 0 else ''}{tx.amount}</td><td>{esc(tx.status)}</td></tr>"
        for tx in txs
    ) or "<tr><td colspan=\"4\">Пока пусто</td></tr>"
    return (
        f"<h3>{ce.BADGE} Экономика и Luna</h3>"
        "<table bordered compact>"
        f"<tr><td>Баланс</td><td><b>{balance}</b></td></tr>"
        f"<tr><td>Создание бота</td><td><b>{price} Luna</b></td></tr>"
        "</table>"
        f"<h4>История создания ботов</h4>"
        f"<table bordered striped compact><tr><th>Когда</th><th>Тип</th><th>Luna</th><th>Статус</th></tr>{rows}</table>"
        "<footer>Одна валюта Luna на всё. Все списания атомарные, повтор защищён.</footer>"
    )


def _dt(ts: int) -> str:
    try:
        return datetime.fromtimestamp(ts).strftime("%d.%m %H:%M")
    except (OSError, ValueError, OverflowError):
        return "—"
