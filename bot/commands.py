"""Реестр команд бота.

Один источник правды для меню Telegram, справки и текстовых алиасов.
Сами обработчики по-прежнему живут в своих роутерах: здесь только имена,
алиасы и короткие описания, чтобы не дублировать списки по проекту.
"""

from __future__ import annotations

from dataclasses import dataclass

from aiogram.types import BotCommand


@dataclass(frozen=True, slots=True)
class CommandSpec:
    name: str  # каноническая команда без «/»
    aliases: tuple[str, ...]  # дополнительные команды и текстовые алиасы
    description: str
    scope: str  # private | group | all
    owner_only: bool = False
    category: str = "internal"


CATEGORIES = {
    "moderation": "Модерация",
    "members": "Участники и списки",
    "automation": "Автоматизация",
    "protection": "Защита и управление",
    "account": "Профиль и Luna",
}


ALL_OPTOUT_ALIASES = (
    "off",
    "on",
    "офф",
    "оф",
    "анрег",
    "рег",
    "он",
    "optout",
    "optin",
    "unreg",
    "не звать",
    "не упоминать",
    "отписаться",
    "отключить призывы",
    "включить призывы",
)
# Без префикса понимаем только однозначные слова и фразы: «он», «on», «off» и т.п.
ALL_OPTOUT_BARE = frozenset(
    {
        "офф",
        "оф",
        "анрег",
        "рег",
        "optout",
        "optin",
        "unreg",
        "отписаться",
        "не звать",
        "не упоминать",
        "отключить призывы",
        "включить призывы",
    }
)

COMMANDS: tuple[CommandSpec, ...] = (
    CommandSpec("start", ("старт", "начать", "begin"), "Главное меню", "private", category="account"),
    CommandSpec(
        "help",
        ("справка", "помощь", "хелп", "команды", "h", "commands", "подробнее"),
        "Справка и поиск по командам",
        "all",
        category="account",
    ),
    CommandSpec(
        "me", ("profile", "профиль", "я", "мой профиль"), "Профиль и баланс Luna", "private", category="account"
    ),
    CommandSpec(
        "setup",
        ("groups", "группы", "настройка", "управление", "config"),
        "Мои группы и подключение",
        "all",
        category="protection",
    ),
    CommandSpec(
        "multibot",
        ("bots", "мультиботы", "мультибот", "мои боты", "боты", "mybots"),
        "Мои мультиботы",
        "private",
        category="account",
    ),
    CommandSpec(
        "buy",
        ("luna", "луна", "купить", "купить луна", "купить люну", "buyluna"),
        "Купить Luna за Telegram Stars",
        "private",
        category="account",
    ),
    CommandSpec(
        "settings",
        ("panel", "админка", "настройки", "панель", "панель группы"),
        "Настройки группы",
        "all",
        category="protection",
    ),
    CommandSpec(
        "status", ("stats", "статус", "состояние", "state"), "Состояние защиты группы", "all", category="protection"
    ),
    CommandSpec("cancel", ("отмена", "отменить", "abort"), "Отменить действие", "private", category="account"),
    CommandSpec(
        "ping",
        (
            "пинг",
            "пинк",
            "понг",
            "pong",
            "тест бота",
            "бот жив",
            "бот живой",
            "ты жив",
            "ты живой",
            "бот тут",
            "бот на месте",
            "бот",
            "жив",
            "живой",
        ),
        "Проверка связи",
        "all",
        category="account",
    ),
    CommandSpec(
        "link",
        (
            "ссылка",
            "ссылка на группу",
            "инвайт",
            "приглашение",
            "чат ссылка",
            "ссылка чата",
            "ссылка на чат",
            "ссылка группы",
            "группа ссылка",
        ),
        "Ссылка на группу",
        "group",
        category="automation",
    ),
    CommandSpec("bina_access", (), "Журнал временного доступа", "group", owner_only=True),
    CommandSpec("a", (), "Панель создателя", "private", owner_only=True),
    CommandSpec("admin", ("админ",), "Админ-меню владельца", "private", owner_only=True),
    CommandSpec("backup", ("бэкап",), "Резервная копия базы", "private", owner_only=True),
    CommandSpec(
        "mute",
        ("мут", "мьют", "замутить", "замьютить", "заглушить", "ро", "тишина", "m", "silence", "ro"),
        "Запретить писать на время",
        "group",
        category="moderation",
    ),
    CommandSpec(
        "unmute",
        ("размут", "размутить", "анмут", "разглушить", "снятьмут", "снять мут", "um", "unsilence"),
        "Снять мут",
        "group",
        category="moderation",
    ),
    CommandSpec(
        "ban", ("бан", "забанить", "блок", "банить", "b", "block"), "Забанить участника", "group", category="moderation"
    ),
    CommandSpec(
        "unban",
        ("разбан", "разбанить", "анбан", "разблок", "снятьбан", "снять бан", "ub", "unblock"),
        "Разбанить участника",
        "group",
        category="moderation",
    ),
    CommandSpec(
        "kick",
        ("кик", "кикнуть", "выгнать", "исключить", "k", "remove"),
        "Исключить из группы с правом вернуться",
        "group",
        category="moderation",
    ),
    CommandSpec(
        "del",
        ("удалить", "дел", "delete", "уд", "убрать", "d"),
        "Удалить сообщение ответом",
        "group",
        category="moderation",
    ),
    CommandSpec(
        "warn",
        ("варн", "варнуть", "пред", "предупреждение", "предупредить", "предуп", "w", "warning"),
        "Выдать предупреждение",
        "group",
        category="moderation",
    ),
    CommandSpec(
        "unwarn",
        ("разварн", "анварн", "снять варн", "снять пред", "снятьпред", "снятьварн", "uw", "delwarn"),
        "Снять последнее предупреждение",
        "group",
        category="moderation",
    ),
    CommandSpec(
        "warns",
        ("варны", "преды", "предупреждения", "warnings"),
        "Предупреждения участника",
        "group",
        category="members",
    ),
    CommandSpec(
        "report", ("репорт", "жалоба", "пожаловаться", "rep"), "Пожаловаться на сообщение", "group", category="members"
    ),
    CommandSpec(
        "staff",
        ("ранги", "админы", "модераторы", "состав", "персонал", "модеры", "mods", "admins"),
        "Состав модерации",
        "group",
        category="members",
    ),
    CommandSpec(
        "rank",
        ("ранг", "мой ранг", "кто я", "звание", "уровень", "role"),
        "Ранг и права участника",
        "group",
        category="members",
    ),
    CommandSpec(
        "promote",
        ("назначить", "повысить", "дать ранг", "повышение", "up"),
        "Назначить ранг",
        "group",
        category="members",
    ),
    CommandSpec(
        "demote",
        ("разжаловать", "понизить", "снять ранг", "понижение", "down"),
        "Понизить или снять ранг",
        "group",
        category="members",
    ),
    CommandSpec(
        "banlist",
        ("банлист", "бан-лист", "бан лист", "баны", "забаненные", "bans", "bl"),
        "Список забаненных",
        "group",
        category="members",
    ),
    CommandSpec(
        "mutelist",
        ("мутлист", "мут-лист", "мут лист", "муты", "замьюченные", "замученные", "заглушенные", "mutes", "ml"),
        "Список замьюченных",
        "group",
        category="members",
    ),
    CommandSpec(
        "warnlist",
        ("предлист", "пред-лист", "пред лист", "варнлист", "варн-лист", "варн лист", "список предов", "wl"),
        "Список с предупреждениями",
        "group",
        category="members",
    ),
    CommandSpec(
        "amnesty",
        ("амнистия", "разбанить всех", "разбан всех", "помилование", "pardon"),
        "Разбанить всех из банлиста",
        "group",
        category="moderation",
    ),
    CommandSpec(
        "trust",
        ("доверие", "доверять", "+доверие", "доверить", "доверенный"),
        "Добавить в доверенные",
        "group",
        category="members",
    ),
    CommandSpec(
        "untrust",
        ("недоверие", "-доверие", "убрать доверие", "снятьдоверие", "снять доверие"),
        "Убрать из доверенных",
        "group",
        category="members",
    ),
    CommandSpec(
        "add",
        ("добавить", "доб", "вернуть", "пригласить", "invite"),
        "Вернуть участника по ссылке",
        "group",
        category="members",
    ),
    CommandSpec(
        "rights",
        ("пк", "права", "доступ", "perms", "permissions"),
        "Права команд по рангам",
        "group",
        category="protection",
    ),
    CommandSpec(
        "all",
        (
            "алл",
            "everyone",
            "олл",
            "все сюда",
            "всем сюда",
            "все",
            "призыв",
            "созвать",
            "сбор",
            "call",
            "tagall",
            *ALL_OPTOUT_ALIASES,
        ),
        "Позвать всех участников (/all off — отказ на 6 часов)",
        "group",
        category="automation",
    ),
    CommandSpec(
        "stopall",
        ("стоппризыв", "отменить призыв", "stopcall"),
        "Остановить текущий призыв",
        "group",
        category="automation",
    ),
    CommandSpec(
        "detective", ("детектив", "сыщик"), "Проверить браки партнёра в общих группах", "group", category="members"
    ),
    CommandSpec(
        "duel", ("дуэль", "рулетка", "русская рулетка", "рр"), "Дуэль-рулетка с участником", "group", category="members"
    ),
    CommandSpec("marry", ("брак", "жениться", "свадьба"), "Предложить брак", "group", category="members"),
    CommandSpec(
        "wed_accept", ("брак да", "принять брак", "свадьба да"), "Принять предложение", "group", category="members"
    ),
    CommandSpec(
        "wed_decline",
        ("брак нет", "отклонить брак", "свадьба нет"),
        "Отклонить предложение",
        "group",
        category="members",
    ),
    CommandSpec("divorce", ("развод", "развестись"), "Расторгнуть свой брак", "group", category="members"),
    CommandSpec("my_marriage", ("мой брак", "моя пара", "мбрак"), "Посмотреть свой брак", "group", category="members"),
    CommandSpec(
        "user_marriage",
        ("твой брак", "твоя пара", "брак участника"),
        "Посмотреть брак участника",
        "group",
        category="members",
    ),
    CommandSpec("marriages", ("браки", "пары", "список браков"), "Браки группы", "group", category="members"),
    CommandSpec("marriage_top", ("топ браков", "топ пар"), "Самые долгие браки", "group", category="members"),
    CommandSpec(
        "marriage_extend",
        ("брак продлить", "продлить брак", "продление брака", "увеличить срок брака"),
        "Продлить брак",
        "group",
        category="members",
    ),
    CommandSpec(
        "marriage_price",
        ("брак цена продления", "цена брака", "цена продления"),
        "Цена дня продления",
        "group",
        category="members",
    ),
    CommandSpec("marriage_pair", ("поженить пару", "создать пару"), "Создать брак пары", "group", category="members"),
    CommandSpec(
        "divorce_pair", ("развести пару", "расторгнуть брак пары"), "Расторгнуть брак пары", "group", category="members"
    ),
    CommandSpec(
        "marriage_reset", ("сброс браков", "очистить браки"), "Сбросить браки группы", "group", category="members"
    ),
    CommandSpec(
        "marriage_left",
        ("развести вышедших", "браки вышедших"),
        "Расторгнуть браки вышедших",
        "group",
        category="members",
    ),
    CommandSpec(
        "marriage_auto", ("авторазвод браков", "авторазвод"), "Настроить авторазвод", "group", category="members"
    ),
    CommandSpec(
        "rules",
        ("правила", "устав", "+правила", "правила чата"),
        "Показать или задать правила",
        "group",
        category="automation",
    ),
    CommandSpec(
        "clear_rules", ("-правила", "- правила", "убрать правила"), "Удалить правила", "group", category="automation"
    ),
    CommandSpec(
        "pin", ("закрепить", "закреп", "пин", "прикрепить"), "Закрепить сообщение", "group", category="moderation"
    ),
    CommandSpec("unpin", ("открепить", "анпин", "снять закреп"), "Открепить сообщение", "group", category="moderation"),
    CommandSpec(
        "kick_inactive",
        ("кик неактив", "кик неактивных", "чистка неактива"),
        "Исключить давно не писавших",
        "group",
        category="moderation",
    ),
    CommandSpec(
        "kick_active",
        ("кик актив", "кик активных", "чистка актива"),
        "Исключить недавно писавших",
        "group",
        category="moderation",
    ),
    CommandSpec(
        "kick_new", ("кик новичков", "чистка новичков"), "Исключить недавно вступивших", "group", category="moderation"
    ),
    CommandSpec(
        "kick_deleted",
        ("кик удалённых", "кик удаленных", "чистка удалённых", "чистка удаленных"),
        "Проверить доступность чистки удалённых аккаунтов",
        "group",
        category="moderation",
    ),
    CommandSpec("menu", ("меню", "главное", "home"), "Главное меню", "private", category="account"),
    CommandSpec("balance", ("баланс", "люна", "bal"), "Баланс Luna", "private", category="account"),
    CommandSpec("id", ("ид", "айди", "userid"), "Показать ID", "all", category="account"),
    CommandSpec(
        "info", ("инфо", "кто", "информация", "who", "userinfo"), "Карточка участника", "group", category="members"
    ),
    CommandSpec(
        "trustlist", ("доверенные", "список доверенных", "trusted"), "Доверенные участники", "group", category="members"
    ),
    CommandSpec(
        "subscription", ("подписка", "обязподписка", "sub"), "Управление подпиской", "group", category="automation"
    ),
    CommandSpec("captcha", ("капча", "проверка входа"), "Порог CAPTCHA при флуде", "group", category="protection"),
    CommandSpec("antiflood", ("антифлуд", "флуд"), "Настройка антифлуда", "group", category="protection"),
    CommandSpec("antispam", ("антиспам", "защита", "спамфильтр"), "Защита группы", "group", category="protection"),
    CommandSpec(
        "antilink", ("антиреклама", "антиссылки", "antiads"), "Реклама от ботов", "group", category="protection"
    ),
)

BY_NAME = {c.name: c for c in COMMANDS}


def _bot_commands(scope: str) -> list[BotCommand]:
    """Команды для меню Telegram: только латиница, без владельческих."""
    return [
        BotCommand(command=c.name, description=c.description)
        for c in COMMANDS
        if c.scope in (scope, "all") and not c.owner_only
    ]


PRIVATE_BOT_COMMANDS = _bot_commands("private")
GROUP_BOT_COMMANDS = _bot_commands("group")


def aliases_of(name: str) -> tuple[str, ...]:
    return BY_NAME[name].aliases


EXPLICIT_ONLY = frozenset(
    [
        "m",
        "b",
        "k",
        "w",
        "d",
        "um",
        "ub",
        "uw",
        "h",
        "bl",
        "ml",
        "wl",
        "rep",
        "up",
        "down",
        "remove",
        "block",
        "warning",
        "тишина",
        "убрать",
        "составить",
        "помилование",
        "сбор",
        "все",
        "созвать",
        "призыв",
        "флуд",
    ]
)
PUBLIC = tuple(c for c in COMMANDS if not c.owner_only)
INDEX: dict[str, CommandSpec] = {}
for spec in COMMANDS:
    for word in (spec.name, *spec.aliases):
        key = word.casefold()
        if key in INDEX:
            raise ValueError(f"Повтор команды: {key}")
        INDEX[key] = spec
MAX_WORDS = max(len(word.split()) for word in INDEX)


def find(alias: str) -> CommandSpec | None:
    return INDEX.get(" ".join(alias.casefold().strip().lstrip("/!.").rstrip("?").split()))


def match(text: str, username: str):
    """Самое длинное полное совпадение. Хвост сообщения не нормализуем."""
    text = text.strip()
    prefix = text[:1] if text.startswith(("/", "!", ".")) else ""
    tokens = text[len(prefix) :].split(maxsplit=MAX_WORDS)
    if not tokens or text[len(prefix) :].startswith((" ", "/", "!", ".")):
        return None
    for n in range(min(MAX_WORDS, len(tokens)), 0, -1):
        words = " ".join(tokens[:n]).casefold()
        hint = words.endswith("?")
        word, sep, to = words.rstrip("?").partition("@")
        if sep and " " in to:
            continue
        if sep and (not to or to != username.casefold()):
            if word in INDEX:
                return None
            continue
        command = INDEX.get(word)
        if command is not None:
            tail = text[len(prefix) :].split(maxsplit=n)
            return command, prefix, word, hint, tail[n] if len(tail) > n else ""
    return None


def example(spec: CommandSpec) -> str:
    sample = {
        "mute": " 30м флуд",
        "ban": " спам",
        "warn": " флуд",
        "promote": " модератор",
        "help": " мут",
        "rights": " бан",
        "all": " Встреча в 19:00",
        "duel": " 10",
        "marry": " @username",
        "user_marriage": " @username",
        "marriage_extend": " 12ч",
        "marriage_pair": " 12345 67890",
        "divorce_pair": " 12345 67890",
        "marriage_auto": " вкл",
        "rules": " Уважайте других участников.",
        "pin": " 123",
        "kick_inactive": " 2д",
        "kick_active": " 1м",
        "kick_new": " 1ч",
    }
    return "/" + spec.name + sample.get(spec.name, "")


def card(spec: CommandSpec, full=False) -> str:
    from .services.ranks import REQUIRED, TITLES

    aliases = spec.aliases if full else spec.aliases[:3]
    target = spec.name in {
        "mute",
        "ban",
        "warn",
        "unmute",
        "unban",
        "unwarn",
        "kick",
        "trust",
        "untrust",
        "promote",
        "demote",
        "add",
    }
    detail = "Ответьте на сообщение или укажите ID участника.\n" if target else ""
    if spec.name in ("del", "report"):
        detail = "Ответьте на сообщение.\n"
    if spec.name in ("mute", "ban", "warn"):
        detail += "Срок и причина необязательны. Например, 1ч30м.\n"
    if spec.name in REQUIRED:
        detail += f"По умолчанию · {TITLES[REQUIRED[spec.name]]} (зависит от группы)\n"
    place = {"private": "Личные сообщения", "group": "В группе", "all": "В группе и личке"}
    return (
        f"<b>/{spec.name}</b> · {spec.description}\n{place[spec.scope]}\n"
        f"{detail}Пример · <code>{example(spec)}</code>\n" + " · ".join(f"<code>!{a}</code>" for a in aliases)
    )
