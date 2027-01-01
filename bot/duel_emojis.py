"""Единая конфигурация эмодзи дуэли. Пустой ID оставляет обычный символ."""

from __future__ import annotations

import json

from . import emoji as ce

KEY = "duel_emoji_ids"
GLYPHS = {
    "duel": "⚔️",
    "challenge": "🔫",
    "blast": "💥",
    "win": "🏆",
    "loss": "💀",
    "clock": "⏰",
    "hourglass": "⌛",
    "spin": "🔄",
    "rematch": "🔁",
    "turn": "👉",
    "accept": "✅",
    "reject": "❌",
    "flag": "🏳️",
    "miss": "😮‍💨",
    "wait": "⏳",
    "rate": "📈",
}
# Идентификатор часов уже используется в Bina. Остальные выбираются из getStickerSet.
DEFAULT_IDS = {"clock": ce.CLOCK.id}


def base_emoji(glyph: str) -> str:
    return glyph.replace("\ufe0f", "").replace("\ufe0e", "")


class DuelIcons:
    def __init__(self, raw: str | None = None) -> None:
        try:
            values = json.loads(raw) if raw else {}
        except ValueError:
            values = {}
        self.ids = DEFAULT_IDS.copy()
        if isinstance(values, dict):
            for key, value in values.items():
                if (
                    key in GLYPHS
                    and isinstance(value, str)
                    and (not value or (value.isascii() and value.isdecimal() and len(value) <= 24))
                ):
                    self.ids[key] = value

    def text(self, key: str) -> str:
        glyph = GLYPHS[key]
        custom = self.ids.get(key)
        return str(ce.Emoji(glyph, custom)) if custom else glyph

    def button(self, key: str, label: str) -> tuple[str, ce.Emoji | None]:
        glyph = GLYPHS[key]
        custom = self.ids.get(key)
        return (label, ce.Emoji(glyph, custom)) if custom else (f"{glyph} {label}", None)
