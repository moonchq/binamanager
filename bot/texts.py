"""Тексты бота.

Rich HTML (sendRichMessage) — только «витринные» экраны: приветствие,
правила, справка, панель, статус, CAPTCHA. Всё короткое — уведомления в
группе, подтверждения, ошибки — обычный Telegram HTML. Тип выбирается
автоматически по разметке (см. rich.is_rich).

Сообщения, которые потом редактируются (панель, CAPTCHA), остаются
rich во всех состояниях."""

from __future__ import annotations

from typing import Sequence

from . import emoji as ce
from .keyboards import BTN_CONNECT, BTN_GROUPS, BTN_HELP, BTN_PICK_CHANNEL, BTN_PICK_GROUP, BTN_PICK_USER, BTN_STATUS, add_to_group_url
from .models import Group, Resource
from .rich import esc, mention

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


def group_added() -> str:
    return (
        f"{ce.WAVE} <b>Спасибо, что добавили!</b>\n"
        "Я проверяю обязательную подписку и защищаю чат от флуда.\n\n"
        "<i>Администратор, нажмите кнопку ниже, чтобы включить защиту.</i>"
    )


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
NO_GROUPS = (
    "Пока нет групп, где вы администратор и бот подключён.\n"
    f"<i>Нажмите «{ce.PLUS} {BTN_CONNECT}» ниже — Telegram сам добавит бота с нужными правами.</i>"
)
CANCELLED = "Отменено."
NOT_IN_INPUT = "Сначала откройте панель группы и выберите действие."
CAPTCHA_NOT_NEEDED = f"{ce.BADGE} Для этой группы проверка не требуется."
PICK_RESOURCE = (
    f"{ce.PLUS} <b>Выберите канал или группу</b> кнопкой ниже — бот получит нужные права автоматически.\n"
    "<i>Можно также прислать @username, ссылку t.me/… , ID или переслать пост из канала.</i>"
)
PICK_TRUSTED = (
    f"{ce.PERSON_ADD} <b>Выберите пользователей</b> кнопкой ниже (до 10 сразу).\n"
    "<i>Можно также прислать числовой ID или переслать сообщение пользователя.</i>"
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


# =====================================================================
# Rich-сообщения (витринные экраны)
# =====================================================================
def welcome_generic(bot_username: str) -> str:
    return (
        f"<h3>{ce.WAVE} Привет!</h3>"
        "<p>Я помогаю администраторам групп: проверяю обязательную подписку и защищаю чат от флуда.</p>"
        "<ul>"
        "<li>В группах с обязательной подпиской пишут только подписчики нужных каналов и групп.</li>"
        "<li>Если слать слишком много сообщений подряд, я попрошу пройти короткую проверку здесь.</li>"
        "</ul>"
        + _button_rows([_button(add_to_group_url(bot_username), "Добавить меня в группу", "success", ce.PLUS)])
        + f"<footer>Управление — кнопками внизу: «{ce.GEAR} {BTN_GROUPS}», «{ce.GAUGE} {BTN_STATUS}», «{ce.INFO} {BTN_HELP}».</footer>"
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
    """Краткая справка; полная — статья в Telegraph (кнопка под сообщением)."""
    return (
        f"<h3>{ce.INFO} Кратко</h3>"
        "<table bordered compact>"
        f"<tr><td>{ce.MEGAPHONE} Подписка</td><td>пишут только подписчики нужных каналов и групп</td></tr>"
        f"<tr><td>{ce.SHIELD} Антифлуд</td><td>проверка в личке, затем временный мут</td></tr>"
        f"<tr><td>{ce.TRASH} Реклама ботов</td><td>удаляет рекламу только в сообщениях ботов</td></tr>"
        f"<tr><td>{ce.HAND} Модерация</td><td>мут, размут, бан, разбан, кик, удалить, доверие</td></tr>"
        "</table>"
        "<h4>Команды в группе</h4>"
        "<p>Ответом на сообщение или с <code>@username</code>: <code>мут 1ч</code>, <code>размут</code>, "
        "<code>бан 7д спам</code>, <code>разбан</code>, <code>кик</code>, <code>удалить</code>. "
        "Работают и <code>/mute</code>, <code>!мут</code>, <code>.ban</code>.</p>"
        "<h4>Поиск</h4>"
        f"<p>Напишите <code>помощь мут</code> или <code>?реклама</code> — пришлю нужный раздел. "
        f"В любом чате: <code>@{esc(bot_username)} бан</code>.</p>"
        + _button_rows([_button(add_to_group_url(bot_username), "Добавить в группу", "success", ce.PLUS)])
        + (
            "<footer>Полная справка со всеми командами — кнопка ниже.</footer>"
            if guide_url else "<footer>Кнопки внизу экрана прячутся свайпом назад.</footer>"
        )
    )


def help_group(bot_username: str, guide_url: str | None) -> str:
    text = (
        f"{ce.INFO} <b>Команды администраторов</b> (ответом на сообщение или с @username):\n"
        "<code>мут 1ч</code> · <code>размут</code> · <code>бан 7д</code> · <code>разбан</code> · "
        "<code>кик</code> · <code>удалить</code> · <code>доверие</code>\n"
        f"Поиск по справке: <code>@{esc(bot_username)} мут</code>"
    )
    if guide_url:
        text += f'\n<a href="{esc(guide_url)}">Полная справка</a>'
    return text


def help_section(section, guide_url: str | None = None) -> str:
    out = f"<h4>{esc(section.title)}</h4><p><i>{esc(section.summary)}</i></p><ul>"
    out += "".join(f"<li>{item}</li>" for item in section.items) + "</ul>"
    return out


def help_results(query: str, sections) -> str:
    if not sections:
        return (
            f"<h4>{ce.INFO} Ничего не нашлось</h4>"
            f"<p>По запросу «{esc(query)}» разделов нет. Попробуйте: <code>мут</code>, <code>бан</code>, "
            "<code>реклама</code>, <code>подписка</code>, <code>капча</code>.</p>"
        )
    return "".join(help_section(sec) for sec in sections)


# =====================================================================
# Модерация (в группе)
# =====================================================================
def mod_done(action: str, target: str, duration: str = "", reason: str = "") -> str:
    lines = {
        "mute": f"{ce.MUTE} {target} — мут {duration}.",
        "unmute": f"{ce.BADGE} {target} — мут снят.",
        "ban": f"{ce.STOP} {target} — бан {duration}.",
        "unban": f"{ce.BADGE} {target} — бан снят, можно вернуться в группу.",
        "kick": f"{ce.HAND} {target} — исключён из группы.",
        "trust": f"{ce.SHIELD_CHECK} {target} — в доверенных.",
        "untrust": f"{ce.SHIELD} {target} — больше не в доверенных.",
    }
    text = lines[action]
    if reason:
        text += f"\n<i>Причина: {esc(reason)}</i>"
    return text


MOD_NO_TARGET = (
    "Кому? Ответьте этой командой на сообщение человека или укажите <code>@username</code> или ID."
)
MOD_UNKNOWN_USER = (
    "Не знаю такого @username: бот запоминает только тех, кто писал при нём. "
    "Ответьте командой на сообщение человека или укажите его ID."
)
MOD_NOT_ADMIN = "Команды модерации доступны только администраторам группы."
MOD_NO_RIGHT = {
    "restrict": "Нужно право администратора «Блокировка участников».",
    "delete": "Нужно право администратора «Удаление сообщений».",
}
MOD_PROTECTED = "Эту команду нельзя применить к администратору группы или к самому боту."
MOD_NO_REPLY = "Ответьте этой командой на сообщение, которое нужно удалить."
MOD_FAILED = "Telegram не выполнил действие. Проверьте права бота в группе."


def mod_bot_rights(need: str) -> str:
    return f"Боту не хватает прав в группе: {need}."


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
    return (
        f"<h3>{ce.GEAR} {esc(group.title)}</h3>"
        "<table bordered compact>"
        f"<tr><td>{ce.MEGAPHONE} Обязательная подписка</td><td>{_on(group.sub_enabled)} · ресурсов: {len(resources)}</td></tr>"
        f"<tr><td>{ce.SHIELD} Антифлуд</td><td>{_on(group.flood_enabled)}</td></tr>"
        f"<tr><td>{ce.PUZZLE} CAPTCHA</td><td>от {group.captcha_threshold} сообщ. за {group.flood_window} с</td></tr>"
        f"<tr><td>{ce.MUTE} Мут</td><td>от {group.mute_threshold} сообщ. → {group.mute_minutes} мин</td></tr>"
        f"<tr><td>{ce.TRASH} Реклама ботов</td><td>{_on(group.ads_enabled)}</td></tr>"
        "</table>"
    )


def choose_group() -> str:
    return f"<h4>{ce.SHIELD} Ваши группы</h4><p>Выберите группу для настройки.</p>"


DELETE_PROMPT = f"<h4>{ce.TRASH} Какой ресурс удалить?</h4>"


def resources_list(group: Group, resources: Sequence[Resource]) -> str:
    if not resources:
        return f"<h4>{ce.LIST} Ресурсы «{esc(group.title)}»</h4><p>Пока пусто — нажмите «{ce.PLUS} Добавить ресурс».</p>"
    rows = "".join(
        f"<tr><td>{i}</td><td>{esc(r.title)}</td><td>{_kind(r)}</td>"
        f"<td>{f'{ce.WARN} нет доступа' if r.error else ce.BADGE}</td></tr>"
        for i, r in enumerate(resources, 1)
    )
    return (
        f"<h4>{ce.LIST} Ресурсы «{esc(group.title)}»</h4>"
        f"<table bordered striped compact><tr><th>#</th><th>Название</th><th>Тип</th><th>Доступ</th></tr>{rows}</table>"
    )


ASK_RESOURCE = (
    f"<h4>{ce.PLUS} Новый обязательный ресурс</h4>"
    f"<p>Нажмите «{ce.MEGAPHONE} {BTN_PICK_CHANNEL}» или «{ce.PEOPLE} {BTN_PICK_GROUP}» внизу экрана.</p>"
    "<footer>Telegram сам добавит бота в выбранный чат с нужными правами.</footer>"
)
ASK_TRUSTED = (
    f"<h4>{ce.PERSON} Доверенные пользователи</h4>"
    f"<p>Нажмите «{ce.PERSON_ADD} {BTN_PICK_USER}» внизу экрана.</p>"
    "<footer>Доверенные не проходят проверку подписки и антифлуд.</footer>"
)


def ask_captcha(group: Group) -> str:
    return (
        f"<h4>{ce.PUZZLE} Порог CAPTCHA</h4>"
        f"<p>Сейчас: <b>{group.captcha_threshold}</b> сообщений за <b>{group.flood_window}</b> секунд.</p>"
        "<p>Выберите вариант или пришлите два числа: <code>сообщений секунд</code>, например <code>8 10</code>.</p>"
        f"<footer>3–50 сообщений, 3–120 секунд, меньше порога мута ({group.mute_threshold}).</footer>"
    )


def ask_mute(group: Group) -> str:
    return (
        f"<h4>{ce.MUTE} Мут</h4>"
        f"<p>Сейчас: от <b>{group.mute_threshold}</b> сообщений за окно → мут на <b>{group.mute_minutes}</b> мин.</p>"
        "<p>Выберите длительность или пришлите два числа: <code>сообщений минут</code>, например <code>14 30</code>.</p>"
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
        f"<tr><td>Чистка рекламы ботов</td><td>{_on(group.ads_enabled)}</td></tr>"
        f"<tr><td>Порог CAPTCHA</td><td>{group.captcha_threshold} сообщ. / {group.flood_window} с</td></tr>"
        f"<tr><td>Мут</td><td>от {group.mute_threshold} сообщ. → {group.mute_minutes} мин</td></tr>"
        f"<tr><td>Доверенных</td><td>{trusted}</td></tr>"
        f"<tr><td>CAPTCHA за 24 ч</td><td>{captchas_24h}</td></tr>"
        f"<tr><td>Мутов за 24 ч</td><td>{mutes_24h}</td></tr>"
        f"<tr><td>Рекламы удалено за 24 ч</td><td>{ads_24h}</td></tr>"
        "</table>"
        f"<h4>Обязательные ресурсы</h4><ul>{res_rows}</ul>"
    )
