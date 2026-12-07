"""Тексты бота.

Rich HTML (sendRichMessage) — только «витринные» экраны: приветствие,
правила, справка, панель, статус, CAPTCHA. Всё короткое — уведомления в
группе, подтверждения, ошибки — обычный Telegram HTML. Тип выбирается
автоматически по разметке (см. rich.is_rich).

Сообщения, которые потом редактируются (панель, CAPTCHA), остаются
rich во всех состояниях."""

from __future__ import annotations

from typing import Sequence

from .keyboards import BTN_CONNECT, BTN_GROUPS, BTN_HELP, BTN_STATUS, add_to_group_url
from .models import Group, Resource
from .rich import esc, mention

KIND_LABEL = {"channel": "канал", "group": "группа"}


def _kind(r: Resource) -> str:
    return KIND_LABEL.get(r.kind, r.kind)


def _on(flag: bool) -> str:
    return "✅ вкл" if flag else "⛔ выкл"


def _button(url: str, label: str, style: str = "primary") -> str:
    return f'<tg-button type="url" style="{style}" url="{esc(url)}">{esc(label)}</tg-button>'


def _button_rows(buttons: Sequence[str]) -> str:
    return "".join(f'<tg-button-row align="center">{b}</tg-button-row>' for b in buttons)


# =====================================================================
# Обычные сообщения (короткие)
# =====================================================================
def sub_notice(user_id: int, name: str, missing: Sequence[Resource], rules_url: str) -> str:
    items = "\n".join(f"• {esc(r.title)}" for r in missing)
    return (
        f"🔒 {mention(user_id, name)}, сообщение удалено.\n"
        f"Чтобы писать в группе, подпишитесь:\n{items}\n\n"
        f'<i>После подписки просто отправьте сообщение ещё раз.</i> <a href="{esc(rules_url)}">Правила</a>'
    )


def captcha_need_start(user_id: int, name: str) -> str:
    return (
        f"⚠️ {mention(user_id, name)}, слишком много сообщений подряд — "
        "отправка ограничена до прохождения проверки.\n"
        "<i>Проверка проходит в личном чате с ботом, нажмите кнопку ниже.</i>"
    )


def rights_alert(group_title: str, need: Sequence[str]) -> str:
    items = "\n".join(f"• {esc(n)}" for n in need)
    return (
        f"⚠️ <b>Боту не хватает прав</b> в «{esc(group_title)}»:\n{items}\n\n"
        "<i>Настройки группы → Администраторы → бот.</i>"
    )


def resource_alert(group_title: str, res: Resource, error: str) -> str:
    return (
        f"⚠️ <b>Не удаётся проверить подписку</b>\n"
        f"Группа «{esc(group_title)}», ресурс «{esc(res.title)}».\n"
        f"<blockquote>{esc(error)}</blockquote>\n"
        "Пока доступ не восстановлен, этот ресурс не проверяется и участников за него не блокирую.\n"
        "<i>Для канала бот должен быть администратором, для группы — участником.</i>"
    )


def group_added() -> str:
    return (
        "👋 <b>Спасибо, что добавили!</b>\n"
        "Я проверяю обязательную подписку и защищаю чат от флуда.\n\n"
        "<i>Администратор, нажмите кнопку ниже, чтобы включить защиту.</i>"
    )


def setup_done(group: Group, need_rights: Sequence[str], in_group: bool = True) -> str:
    text = f"✅ <b>Защита подключена</b> в «{esc(group.title)}»."
    if need_rights:
        text += "\n\n⚠️ Выдайте боту права:\n" + "\n".join(f"• {esc(n)}" for n in need_rights)
    if in_group:
        text += "\n\n<i>Настройки — в личном чате с ботом.</i>"
    return text


ANONYMOUS_ADMIN = (
    "Вы пишете анонимно от имени группы, и бот не может проверить, что вы администратор.\n"
    "<i>Отключите «Анонимность» в своих правах или настройте группу из лички с ботом.</i>"
)
NOT_ADMIN = "⛔ Это действие доступно только администраторам группы."
NO_GROUPS = (
    "Пока нет групп, где вы администратор и бот подключён.\n"
    f"<i>Нажмите «{BTN_CONNECT}» ниже — Telegram сам добавит бота с нужными правами.</i>"
)
CANCELLED = "Отменено."
NOT_IN_INPUT = "Сначала откройте панель группы и выберите действие."
CAPTCHA_NOT_NEEDED = "✅ Для этой группы проверка не требуется."
PICK_RESOURCE = (
    "👇 <b>Выберите канал или группу</b> кнопкой ниже — бот получит нужные права автоматически.\n"
    "<i>Можно также прислать @username, ссылку t.me/… , ID или переслать пост из канала.</i>"
)
PICK_TRUSTED = (
    "👇 <b>Выберите пользователей</b> кнопкой ниже (до 10 сразу).\n"
    "<i>Можно также прислать числовой ID или переслать сообщение пользователя.</i>"
)
TYPE_VALUE = "⌨️ Выберите вариант в сообщении выше или пришлите свои числа."


def added_resource(title: str, existed: bool) -> str:
    return f"ℹ️ «{esc(title)}» уже в списке." if existed else f"✅ Добавлено: <b>{esc(title)}</b>"


def added_trusted(added: int, existed: int) -> str:
    parts = []
    if added:
        parts.append(f"✅ Добавлено в доверенные: <b>{added}</b>")
    if existed:
        parts.append(f"ℹ️ Уже были доверенными: {existed}")
    return "\n".join(parts) or "Никого не добавлено."


def error(text: str) -> str:
    return f"⚠️ {esc(text)}"


# =====================================================================
# Rich-сообщения (витринные экраны)
# =====================================================================
def welcome_generic(bot_username: str) -> str:
    return (
        "<h3>👋 Привет!</h3>"
        "<p>Я помогаю администраторам групп: проверяю обязательную подписку и защищаю чат от флуда.</p>"
        "<ul>"
        "<li>В группах с обязательной подпиской пишут только подписчики нужных каналов и групп.</li>"
        "<li>Если слать слишком много сообщений подряд, я попрошу пройти короткую проверку здесь.</li>"
        "</ul>"
        + _button_rows([_button(add_to_group_url(bot_username), "➕ Добавить меня в группу", "success")])
        + f"<footer>Управление — кнопками внизу: «{BTN_GROUPS}», «{BTN_STATUS}», «{BTN_HELP}».</footer>"
    )


def welcome_group(group: Group, resources: Sequence[Resource]) -> str:
    out = f"<h3>📌 Правила «{esc(group.title)}»</h3>"
    if group.sub_enabled and resources:
        out += "<p>Чтобы писать в группе, подпишитесь:</p>"
        out += _button_rows([_button(r.url, f"📢 {r.title} · {_kind(r)}") for r in resources[:10]])
        out += "<p>После подписки просто напишите в группу — я проверю подписку при следующем сообщении.</p>"
    else:
        out += "<p>Обязательной подписки в этой группе сейчас нет.</p>"
    if group.flood_enabled:
        out += "<footer>🛡 Включена защита от флуда: при слишком частых сообщениях потребуется проверка.</footer>"
    return out


def help_private(bot_username: str) -> str:
    return (
        "<h3>ℹ️ Как пользоваться</h3>"
        "<table bordered compact>"
        "<tr><th>Кнопка</th><th>Что делает</th></tr>"
        f"<tr><td>{BTN_CONNECT}</td><td>Выбрать группу — Telegram сам добавит бота с правами</td></tr>"
        f"<tr><td>{BTN_GROUPS}</td><td>Панель настроек ваших групп</td></tr>"
        f"<tr><td>{BTN_STATUS}</td><td>Права бота и состояние защиты</td></tr>"
        "</table>"
        "<h4>Обязательные ресурсы</h4>"
        "<ul>"
        "<li>Канал — бот должен быть администратором (минимальных прав достаточно).</li>"
        "<li>Группа — бот должен быть участником.</li>"
        "<li>Кнопка «📢 Выбрать канал» в панели выдаст эти права сама.</li>"
        "</ul>"
        + _button_rows([_button(add_to_group_url(bot_username), "➕ Добавить в группу", "success")])
        + "<footer>Отписку бот видит сразу, если он администратор ресурса. "
        "Иначе — при следующем сообщении пользователя.</footer>"
    )


def captcha(group_title: str, question: str) -> str:
    return (
        "<h3>🛡 Проверка</h3>"
        f"<p>В группе <b>{esc(group_title)}</b> от вас пришло слишком много сообщений подряд. "
        "Подтвердите, что вы человек:</p>"
        f"<h2>{esc(question)} = ?</h2>"
        "<footer>Действует 10 минут. Неверный ответ — новая задача.</footer>"
    )


CAPTCHA_SOLVED = (
    "<h3>✅ Проверка пройдена</h3>"
    "<p>Ограничение антифлуда снято, можно снова писать в группу.</p>"
    "<footer>Если был выдан временный мут, он закончится сам в назначенное время.</footer>"
)
CAPTCHA_WRONG = "<h3>❌ Неверно</h3><p>Отправил новую задачу ниже.</p>"
CAPTCHA_WRONG_FINAL = "<h3>❌ Неверно</h3>"
CAPTCHA_LIMIT = "<h3>⏳ Слишком много попыток</h3><p>Попробуйте позже: напишите в группу, и я пришлю новую проверку.</p>"
CAPTCHA_EXPIRED = "<h3>⌛ Проверка устарела</h3>"
CAPTCHA_USED = "Эта проверка уже использована."
CAPTCHA_FOREIGN = "Эта проверка выдана не вам."


def panel(group: Group, resources: Sequence[Resource]) -> str:
    return (
        f"<h3>⚙️ {esc(group.title)}</h3>"
        "<table bordered compact>"
        f"<tr><td>📢 Обязательная подписка</td><td>{_on(group.sub_enabled)} · ресурсов: {len(resources)}</td></tr>"
        f"<tr><td>🛡 Антифлуд</td><td>{_on(group.flood_enabled)}</td></tr>"
        f"<tr><td>🧩 CAPTCHA</td><td>от {group.captcha_threshold} сообщ. за {group.flood_window} с</td></tr>"
        f"<tr><td>🔇 Мут</td><td>от {group.mute_threshold} сообщ. → {group.mute_minutes} мин</td></tr>"
        "</table>"
    )


def choose_group() -> str:
    return "<h4>🛡 Ваши группы</h4><p>Выберите группу для настройки.</p>"


DELETE_PROMPT = "<h4>➖ Какой ресурс удалить?</h4>"


def resources_list(group: Group, resources: Sequence[Resource]) -> str:
    if not resources:
        return f"<h4>📋 Ресурсы «{esc(group.title)}»</h4><p>Пока пусто — нажмите «➕ Добавить ресурс».</p>"
    rows = "".join(
        f"<tr><td>{i}</td><td>{esc(r.title)}</td><td>{_kind(r)}</td>"
        f"<td>{'⚠️ нет доступа' if r.error else '✅'}</td></tr>"
        for i, r in enumerate(resources, 1)
    )
    return (
        f"<h4>📋 Ресурсы «{esc(group.title)}»</h4>"
        f"<table bordered striped compact><tr><th>#</th><th>Название</th><th>Тип</th><th>Доступ</th></tr>{rows}</table>"
    )


ASK_RESOURCE = (
    "<h4>➕ Новый обязательный ресурс</h4>"
    "<p>Нажмите «📢 Выбрать канал» или «👥 Выбрать группу» внизу экрана.</p>"
    "<footer>Telegram сам добавит бота в выбранный чат с нужными правами.</footer>"
)
ASK_TRUSTED = (
    "<h4>👤 Доверенные пользователи</h4>"
    "<p>Нажмите «👤 Выбрать пользователя» внизу экрана.</p>"
    "<footer>Доверенные не проходят проверку подписки и антифлуд.</footer>"
)


def ask_captcha(group: Group) -> str:
    return (
        "<h4>🧩 Порог CAPTCHA</h4>"
        f"<p>Сейчас: <b>{group.captcha_threshold}</b> сообщений за <b>{group.flood_window}</b> секунд.</p>"
        "<p>Выберите вариант или пришлите два числа: <code>сообщений секунд</code>, например <code>8 10</code>.</p>"
        f"<footer>3–50 сообщений, 3–120 секунд, меньше порога мута ({group.mute_threshold}).</footer>"
    )


def ask_mute(group: Group) -> str:
    return (
        "<h4>🔇 Мут</h4>"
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
) -> str:
    rights = "✅ все нужные права есть" if not need_rights else "⚠️ не хватает: " + ", ".join(esc(n) for n in need_rights)
    res_rows = "".join(
        f"<li>{esc(r.title)} — {'⚠️ нет доступа для проверки' if r.error else '✅'}</li>" for r in resources
    ) or "<li>нет</li>"
    return (
        f"<h3>📊 Статус «{esc(group.title)}»</h3>"
        "<table bordered compact>"
        f"<tr><td>Права бота</td><td>{rights}</td></tr>"
        f"<tr><td>Обязательная подписка</td><td>{_on(group.sub_enabled)}</td></tr>"
        f"<tr><td>Антифлуд</td><td>{_on(group.flood_enabled)}</td></tr>"
        f"<tr><td>Порог CAPTCHA</td><td>{group.captcha_threshold} сообщ. / {group.flood_window} с</td></tr>"
        f"<tr><td>Мут</td><td>от {group.mute_threshold} сообщ. → {group.mute_minutes} мин</td></tr>"
        f"<tr><td>Доверенных</td><td>{trusted}</td></tr>"
        f"<tr><td>CAPTCHA за 24 ч</td><td>{captchas_24h}</td></tr>"
        f"<tr><td>Мутов за 24 ч</td><td>{mutes_24h}</td></tr>"
        "</table>"
        f"<h4>Обязательные ресурсы</h4><ul>{res_rows}</ul>"
    )
