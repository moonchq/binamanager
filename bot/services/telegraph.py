"""Полная справка — статья в Telegraph (telegra.ph): открывается прямо
в Telegram (Instant View), с оглавлением и поиском по странице.

Страница создаётся при первом запуске и обновляется только при изменении
текста справки (хэш хранится в БД). Один запрос без повторов: если Telegraph
недоступен, бот работает дальше, а кнопка полной справки просто не показывается."""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Sequence
from html.parser import HTMLParser
from typing import ClassVar

import aiohttp

from ..commands import PUBLIC
from ..help_docs import Section
from ..repository import Repository

log = logging.getLogger(__name__)

API = "https://api.telegra.ph"
KV_KEY = "telegraph_help"
TIMEOUT = aiohttp.ClientTimeout(total=15)


class _ToNodes(HTMLParser):
    """Простой HTML (b, i, code, a) -> узлы Telegraph."""

    TAGS: ClassVar[dict[str, str]] = {"b": "b", "strong": "b", "i": "i", "em": "i", "code": "code", "a": "a"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root: list = []
        self.stack: list[list] = [self.root]

    def handle_starttag(self, tag, attrs):
        if tag not in self.TAGS:
            return
        node: dict = {"tag": self.TAGS[tag], "children": []}
        if tag == "a":
            node["attrs"] = {"href": dict(attrs).get("href", "")}
        self.stack[-1].append(node)
        self.stack.append(node["children"])

    def handle_endtag(self, tag):
        if tag in self.TAGS and len(self.stack) > 1:
            self.stack.pop()

    def handle_data(self, data):
        if data:
            self.stack[-1].append(data)


def to_nodes(html: str) -> list:
    parser = _ToNodes()
    parser.feed(html)
    parser.close()
    return parser.root


def anchor(title: str) -> str:
    """Так Telegraph формирует якорь заголовка."""
    return title.replace(" ", "-")


def build_content(bot_username: str, sections: Sequence[Section]) -> list:
    groups: dict[str, list[Section]] = {}
    for s in sections:
        groups.setdefault(s.group, []).append(s)
    content: list = [
        {
            "tag": "p",
            "children": [
                (
                    "Bina проверяет обязательную подписку, защищает группу от флуда, рекламы и мата, "
                    "даёт администраторам команды модерации и помогает подключить мультиботов. Найти нужное: "
                ),
                {"tag": "code", "children": ["Ctrl+F"]},
                " на странице, ",
                {"tag": "code", "children": ["помощь мут"]},
                " в личке с ботом или ",
                {"tag": "code", "children": [f"@{bot_username} мут"]},
                " в любом чате.",
            ],
        },
        {"tag": "h3", "children": ["Содержание"]},
    ]
    for name, items in groups.items():
        content.append({"tag": "p", "children": [{"tag": "b", "children": [name]}]})
        content.append(
            {
                "tag": "ul",
                "children": [
                    {
                        "tag": "li",
                        "children": [
                            {"tag": "a", "attrs": {"href": f"#{anchor(s.title)}"}, "children": [s.title]},
                            f" — {s.summary}",
                        ],
                    }
                    for s in items
                ],
            }
        )
    for name, items in groups.items():
        content.append({"tag": "hr"})
        content.append({"tag": "h3", "children": [name]})
        for s in items:
            # Алиасы уже вынесены в указатель. Для команд оставляем синтаксис и первый пример.
            lines = (
                s.items
                if not s.actions
                else (*s.notes, *[v for v in s.items if v.startswith("Пример:")][:1], s.items[-1])
            )
            content.append({"tag": "h4", "children": [s.title]})
            content.append({"tag": "p", "children": [{"tag": "i", "children": [s.summary]}]})
            content.append({"tag": "ul", "children": [{"tag": "li", "children": to_nodes(i)} for i in lines]})
    content.append({"tag": "hr"})
    content.append(
        {
            "tag": "p",
            "children": [
                "Бот: ",
                {"tag": "a", "attrs": {"href": f"https://t.me/{bot_username}"}, "children": [f"@{bot_username}"]},
            ],
        }
    )
    content.append({"tag": "h4", "children": ["Команды и алиасы"]})
    for spec in PUBLIC:
        names = ", ".join((spec.name, *spec.aliases))
        content.append({"tag": "p", "children": [f"/{names} — {spec.description}"]})
    return content


async def _call(session: aiohttp.ClientSession, method: str, **params) -> dict:
    payload = {
        k: (json.dumps(v, ensure_ascii=False, separators=(",", ":")) if isinstance(v, (list, dict)) else v)
        for k, v in params.items()
    }
    async with session.post(f"{API}/{method}", data=payload) as resp:
        data = await resp.json(content_type=None)
    if not data.get("ok"):
        raise RuntimeError(f"Telegraph {method}: {data.get('error')}")
    return data["result"]


async def publish_help(repo: Repository, bot_username: str, sections: Sequence[Section]) -> str | None:
    """URL статьи со справкой или None, если Telegraph недоступен."""
    title = f"Справка @{bot_username}"
    content = build_content(bot_username, sections)
    digest = hashlib.sha256(json.dumps([title, content], ensure_ascii=False).encode()).hexdigest()
    try:
        saved = json.loads(await repo.kv_get(KV_KEY) or "{}")
        if not isinstance(saved, dict):
            return None
    except ValueError:
        return None
    if saved.get("hash") == digest and saved.get("url"):
        return saved["url"]
    try:
        async with aiohttp.ClientSession(trust_env=True, timeout=TIMEOUT) as session:
            token = saved.get("token")
            if not token:
                account = await _call(
                    session, "createAccount", short_name=bot_username[:32], author_name=f"@{bot_username}"
                )
                token = account["access_token"]
            common = {
                "access_token": token,
                "title": title,
                "author_name": f"@{bot_username}",
                "author_url": f"https://t.me/{bot_username}",
                "content": content,
            }
            if saved.get("path"):
                page = await _call(session, f"editPage/{saved['path']}", **common)
            else:
                page = await _call(session, "createPage", **common)
    except (
        aiohttp.ClientError,
        TimeoutError,
        KeyError,
        ValueError,
        TypeError,
        RuntimeError,
    ) as e:  # сеть, формат ответа — бот работает и без статьи
        log.warning("Не удалось опубликовать справку в Telegraph: %s", type(e).__name__)
        return saved.get("url")
    await repo.kv_set(KV_KEY, json.dumps({"token": token, "path": page["path"], "url": page["url"], "hash": digest}))
    log.info("Справка опубликована: %s", page["url"])
    return page["url"]
