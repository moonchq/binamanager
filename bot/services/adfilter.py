"""Решение «реклама или нет» для сообщения другого бота (бета). Правила — в ads.py.

Здесь же:
  * «просили ли ботов»: человек написал команду, упомянул бота или ответил
    боту — минуту ответы ботов считаются ответом на просьбу;
  * обучение: удалённые чужие ссылки запоминаются; ссылка, удалённая как
    реклама в двух разных группах, дальше удаляется сразу и везде."""

from __future__ import annotations

import re
import time

from aiogram.types import Message
from .. import texts

from ..repository import Repository
from . import ads
from .cache import TTLCache
from .tglinks import LinkInspector

ASKED_WINDOW = 60  # секунд после просьбы к ботам их сообщения — ответ, а не самодеятельность
MAX_INSPECT = 3  # сколько чужих ссылок одного сообщения проверять на t.me
_BOT_MENTION = re.compile(r"@[a-z][a-z0-9_]{2,30}bot\b", re.I)


class AdFilter:
    def __init__(self, repo: Repository, inspector: LinkInspector | None = None, clock=time.monotonic) -> None:
        self.repo = repo
        self.inspector = inspector
        self._asked: TTLCache[bool] = TTLCache(max_size=100_000, clock=clock)

    # ---------- просьбы к ботам ----------
    def note_human(self, message: Message) -> None:
        """Человек позвал бота: команда, @…bot или ответ на сообщение бота."""
        text = message.text or message.caption or ""
        reply = message.reply_to_message
        if (text.startswith("/") or _BOT_MENTION.search(text)
                or (reply is not None and reply.from_user is not None and reply.from_user.is_bot)):
            self._asked.set(message.chat.id, True, ASKED_WINDOW)

    def unprompted(self, message: Message) -> bool:
        """Бот написал сам: не ответ человеку, не inline и никто не звал ботов."""
        if message.via_bot is not None:
            return False  # inline-результат выбрал человек
        reply = message.reply_to_message
        if reply is not None and reply.from_user is not None and not reply.from_user.is_bot:
            return False
        return not self._asked.get(message.chat.id)

    # ---------- решение ----------
    async def check(self, message: Message, own: set[str]) -> ads.AdVerdict | None:
        text = ads.full_text(message)
        links = ads.extract_links(message, own)
        tg = tuple(links.telegram)

        learned = await self.repo.learned_ad_targets()
        for key in tg:
            if key.lower() in learned:
                return ads.AdVerdict(texts.ADS_LINK_SEEN.format(_show(key)), tg)
        if ads.has_marker(text):
            return ads.AdVerdict(texts.ADS_MARK, tg)
        words = ads.ad_words(text)
        # Слова в самих ссылках: @casino_bonus, 1xbet.com — тоже признак.
        names = " ".join([k.replace("_", " ") for k in tg if not k.startswith("+")]
                         + [d.replace("-", " ").replace(".", " ") for d in links.sites])
        both = words + [w for w in ads.ad_words(names) if w not in words]
        if len(both) >= 2:  # одного слова в имени ссылки мало: @free_music — не реклама
            return ads.AdVerdict(texts.ADS_WORDS.format(both[0], both[1]), tg)

        if tg:
            if self.inspector is not None:
                for key in tg[:MAX_INSPECT]:
                    target = await self.inspector.inspect(key)
                    found = ads.ad_words(target.text) if target else []
                    if found:
                        name = f"«{target.title}»" if target.title else _show(key)
                        return ads.AdVerdict(texts.ADS_LEADS_TO.format(target.label, name, found[0]), tg)
            if self.unprompted(message):
                return ads.AdVerdict(texts.ADS_UNPROMPTED_TG.format(_show(tg[0])), tg)
            if words:
                return ads.AdVerdict(texts.ADS_LEADS_AND_WORD.format(_show(tg[0]), words[0]), tg)
        if links.sites and words and self.unprompted(message):
            return ads.AdVerdict(texts.ADS_UNPROMPTED_SITE.format(links.sites[0], words[0]), tg)
        return None


def _show(key: str) -> str:
    return f"t.me/{key}" if key.startswith("+") else f"@{key}"
