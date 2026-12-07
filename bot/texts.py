"""Все тексты бота в формате Rich HTML (sendRichMessage)."""

from __future__ import annotations

from typing import Sequence

from .models import Group, Resource
from .rich import esc, mention

KIND_LABEL = {"channel": "канал", "group": "группа"}


def _on(flag: bool) -> str:
    return "✅ включена" if flag else "⛔ выключена"


def _on_m(flag: bool) -> str:
    return "✅ включён" if flag else "⛔ выключен"


# ---------- группа ----------
def sub_notice(user_id: int, name: str, missing: Sequence[Resource], rules_url: str) -> str:
    items = "".join(f"<li>{esc(r.title)} <i>({KIND_LABEL.get(r.kind, r.kind)})</i></li>" for r in missing)
    return (
        f"<p>🔒 {mention(user_id, name)}, сообщение удалено: чтобы писать в этой группе, "
        f"нужна подписка.</p>"
        f"<ul>{items}</ul>"
        "<footer>Подпишитесь по кнопкам ниже и просто отправьте сообщение ещё раз. "
        f'<a href="{esc(rules_url)}">Правила в личке</a></footer>'
    )


def captcha_need_start(user_id: int, name: str) -> str:
    return (
        f"<p>⚠️ {mention(user_id, name)}, слишком много сообщений подряд. "
        "Отправка ограничена, пока вы не пройдёте проверку.</p>"
        "<footer>Проверка проходит в личном чате с ботом — нажмите кнопку ниже.</footer>"
    )


def rights_alert(group_title: str, need: Sequence[str]) -> str:
    items = "".join(f"<li>{esc(n)}</li>" for n in need)
    return (
        "<h4>⚠️ Боту не хватает прав</h4>"
        f"<p>В группе <b>{esc(group_title)}</b> защита работает не полностью. Выдайте боту:</p>"
        f"<ul>{items}</ul>"
        "<footer>Настройки группы → Администраторы → бот.</footer>"
    )


def resource_alert(group_title: str, res: Resource, error: str) -> str:
    return (
        "<h4>⚠️ Не удаётся проверить подписку</h4>"
        f"<p>Группа <b>{esc(group_title)}</b>, ресурс <b>{esc(res.title)}</b>.</p>"
        f"<blockquote>{esc(error)}</blockquote>"
        "<p>Пока доступ не восстановлен, этот ресурс не проверяется — участников за него не блокирую.</p>"
        "<footer>Для канала бот должен быть администратором, для группы — участником.</footer>"
    )


# ---------- личка ----------
def welcome_generic(bot_username: str) -> str:
    return (
        "<h3>👋 Привет!</h3>"
        "<p>Я помогаю администраторам групп: проверяю обязательную подписку и защищаю чат от флуда.</p>"
        "<ul>"
        "<li>В группах с обязательной подпиской писать могут только подписчики нужных каналов и групп.</li>"
        "<li>Если отправлять слишком много сообщений подряд, я попрошу пройти короткую проверку здесь, в личке.</li>"
        "</ul>"
        "<footer>Администратор? Добавьте меня в группу администратором и напишите там /setup.</footer>"
    )


def welcome_group(group: Group, resources: Sequence[Resource]) -> str:
    head = f"<h3>👋 Правила группы «{esc(group.title)}»</h3>"
    if group.sub_enabled and resources:
        items = "".join(f"<li>{esc(r.title)} <i>({KIND_LABEL.get(r.kind, r.kind)})</i></li>" for r in resources)
        body = (
            "<p>Чтобы писать в группе, подпишитесь:</p>"
            f"<ul>{items}</ul>"
            "<p>После подписки просто напишите в группу — я проверю подписку при следующем сообщении.</p>"
        )
    else:
        body = "<p>Обязательной подписки в этой группе сейчас нет.</p>"
    flood = (
        "<p>🛡 Включена защита от флуда: при слишком частых сообщениях отправка ограничивается до прохождения проверки.</p>"
        if group.flood_enabled
        else ""
    )
    return head + body + flood


def captcha(group_title: str, question: str) -> str:
    return (
        "<h3>🛡 Проверка</h3>"
        f"<p>В группе <b>{esc(group_title)}</b> от вас пришло слишком много сообщений подряд. "
        "Подтвердите, что вы человек:</p>"
        f"<h2>{esc(question)} = ?</h2>"
        "<footer>Проверка действует 10 минут. Неверный ответ — новая задача.</footer>"
    )


CAPTCHA_SOLVED = (
    "<h3>✅ Проверка пройдена</h3>"
    "<p>Ограничение антифлуда снято, можно снова писать в группу.</p>"
    "<footer>Если был выдан временный мут, он закончится сам в назначенное время.</footer>"
)
CAPTCHA_WRONG = "<h3>❌ Неверно</h3><p>Отправил новую задачу ниже.</p>"
CAPTCHA_LIMIT = (
    "<h3>⏳ Слишком много попыток</h3><p>Попробуйте позже: напишите в группу, и я пришлю новую проверку.</p>"
)
CAPTCHA_EXPIRED = "<p>⌛ Эта проверка устарела.</p>"
CAPTCHA_USED = "Эта проверка уже использована."
CAPTCHA_FOREIGN = "Эта проверка выдана не вам."
CAPTCHA_NOT_NEEDED = "<p>✅ Для этой группы проверка не требуется.</p>"


def help_private() -> str:
    return (
        "<h3>ℹ️ Справка</h3>"
        "<table bordered compact>"
        "<tr><th>Команда</th><th>Что делает</th></tr>"
        "<tr><td>/start</td><td>Приветствие и правила</td></tr>"
        "<tr><td>/setup</td><td>Панель настроек ваших групп</td></tr>"
        "<tr><td>/status</td><td>Состояние защиты и подписки</td></tr>"
        "<tr><td>/help</td><td>Эта справка</td></tr>"
        "</table>"
        "<h4>Как подключить группу</h4>"
        "<ol>"
        "<li>Добавьте бота в группу и сделайте администратором с правами «Удаление сообщений» и «Блокировка участников».</li>"
        "<li>Напишите в группе /setup.</li>"
        "<li>Добавьте обязательные каналы и группы в панели. В канале бот должен быть администратором, в группе — участником.</li>"
        "</ol>"
        "<footer>Отписку бот видит сразу, только если он администратор ресурса (событие chat_member). "
        "Иначе — при следующем сообщении пользователя.</footer>"
    )


# ---------- панель ----------
def panel(group: Group, resources: Sequence[Resource]) -> str:
    return (
        f"<h3>⚙️ {esc(group.title)}</h3>"
        "<table bordered compact>"
        f"<tr><td>Обязательная подписка</td><td>{_on(group.sub_enabled)}</td></tr>"
        f"<tr><td>Ресурсов</td><td>{len(resources)}</td></tr>"
        f"<tr><td>Антифлуд</td><td>{_on_m(group.flood_enabled)}</td></tr>"
        f"<tr><td>CAPTCHA</td><td>от {group.captcha_threshold} сообщ. за {group.flood_window} с</td></tr>"
        f"<tr><td>Мут</td><td>от {group.mute_threshold} сообщ. за {group.flood_window} с → {group.mute_minutes} мин</td></tr>"
        "</table>"
    )


def resources_list(group: Group, resources: Sequence[Resource]) -> str:
    if not resources:
        return f"<h4>📋 Ресурсы «{esc(group.title)}»</h4><p>Пока пусто.</p>"
    rows = "".join(
        f"<tr><td>{i}</td><td>{esc(r.title)}</td><td>{KIND_LABEL.get(r.kind, r.kind)}</td>"
        f"<td>{'⚠️ нет доступа' if r.error else '✅'}</td></tr>"
        for i, r in enumerate(resources, 1)
    )
    return (
        f"<h4>📋 Ресурсы «{esc(group.title)}»</h4>"
        f"<table bordered striped compact><tr><th>#</th><th>Название</th><th>Тип</th><th>Доступ</th></tr>{rows}</table>"
    )


ASK_RESOURCE = (
    "<h4>➕ Новый обязательный ресурс</h4>"
    "<p>Пришлите одно из:</p>"
    "<ul><li>@username или ссылку t.me/username</li>"
    "<li>числовой ID (например, -1001234567890)</li>"
    "<li>пересланный пост из канала</li></ul>"
    "<footer>Канал: бот должен быть администратором. Группа: бот должен быть участником. /cancel — отмена.</footer>"
)
ASK_TRUSTED = (
    "<h4>👤 Доверенный пользователь</h4>"
    "<p>Пришлите числовой ID пользователя или перешлите его сообщение.</p>"
    "<footer>Доверенные не проходят проверку подписки и антифлуд. /cancel — отмена.</footer>"
)


def ask_captcha(group: Group) -> str:
    return (
        "<h4>🛡 Порог CAPTCHA</h4>"
        f"<p>Сейчас: <b>{group.captcha_threshold}</b> сообщений за <b>{group.flood_window}</b> секунд.</p>"
        "<p>Пришлите два числа: <code>сообщений секунд</code>, например <code>8 10</code>.</p>"
        "<footer>Допустимо: 3–50 сообщений, 3–120 секунд. /cancel — отмена.</footer>"
    )


def ask_mute(group: Group) -> str:
    return (
        "<h4>🔇 Порог и длительность мута</h4>"
        f"<p>Сейчас: от <b>{group.mute_threshold}</b> сообщений за окно → мут на <b>{group.mute_minutes}</b> мин.</p>"
        "<p>Пришлите два числа: <code>сообщений минут</code>, например <code>14 30</code>.</p>"
        f"<footer>Порог мута должен быть больше порога CAPTCHA ({group.captcha_threshold}). "
        "Длительность 1–43200 мин. /cancel — отмена.</footer>"
    )


def status(
    group: Group,
    resources: Sequence[Resource],
    need_rights: Sequence[str],
    trusted: int,
    mutes_24h: int,
    captchas_24h: int,
) -> str:
    rights = (
        "✅ все нужные права есть" if not need_rights else "⚠️ не хватает: " + ", ".join(esc(n) for n in need_rights)
    )
    res_rows = "".join(
        f"<li>{esc(r.title)} — {'⚠️ нет доступа для проверки' if r.error else '✅'}</li>" for r in resources
    ) or "<li>нет</li>"
    return (
        f"<h3>📊 Статус «{esc(group.title)}»</h3>"
        "<table bordered compact>"
        f"<tr><td>Права бота</td><td>{rights}</td></tr>"
        f"<tr><td>Обязательная подписка</td><td>{_on(group.sub_enabled)}</td></tr>"
        f"<tr><td>Антифлуд</td><td>{_on_m(group.flood_enabled)}</td></tr>"
        f"<tr><td>Порог CAPTCHA</td><td>{group.captcha_threshold} сообщ. / {group.flood_window} с</td></tr>"
        f"<tr><td>Мут</td><td>от {group.mute_threshold} сообщ. → {group.mute_minutes} мин</td></tr>"
        f"<tr><td>Доверенных</td><td>{trusted}</td></tr>"
        f"<tr><td>CAPTCHA за 24 ч</td><td>{captchas_24h}</td></tr>"
        f"<tr><td>Мутов за 24 ч</td><td>{mutes_24h}</td></tr>"
        "</table>"
        f"<h4>Обязательные ресурсы</h4><ul>{res_rows}</ul>"
    )


def setup_done(group: Group, need_rights: Sequence[str], panel_in_dm: bool) -> str:
    rights = (
        "<p>✅ Все нужные права есть.</p>"
        if not need_rights
        else "<p>⚠️ Выдайте боту права:</p><ul>" + "".join(f"<li>{esc(n)}</li>" for n in need_rights) + "</ul>"
    )
    where = (
        "<footer>Панель настроек отправлена вам в личные сообщения.</footer>"
        if panel_in_dm
        else "<footer>Откройте личный чат с ботом кнопкой ниже и напишите /setup — там панель настроек.</footer>"
    )
    return f"<h4>✅ Группа «{esc(group.title)}» подключена</h4>{rights}{where}"


NOT_ADMIN = "<p>⛔ Это действие доступно только администраторам группы.</p>"
CHOOSE_GROUP = "<h4>Выберите группу</h4>"
NO_GROUPS = (
    "<p>Не нашёл групп, где вы администратор и бот подключён.</p>"
    "<footer>Добавьте бота в группу администратором и напишите там /setup.</footer>"
)
CANCELLED = "<p>Отменено.</p>"
