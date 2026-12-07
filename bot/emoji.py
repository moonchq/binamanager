"""Премиум-эмодзи (custom emoji) бота.

Все иконки из одного набора — SF Symbols (t.me/addemoji/SFSymbols): анимированные
и адаптивные, то есть перекрашиваются под цвет текста и тему Telegram.

Бот может отправлять custom emoji, если у его владельца есть Telegram Premium.
Без Premium Telegram покажет обычный эмодзи-заменитель — бот продолжит работать.

В тексте:   f"{ce.SHIELD} Защита"      -> <tg-emoji emoji-id="…">🛡</tg-emoji> Защита
На кнопке:  Btn(text="Защита", icon_custom_emoji_id=ce.SHIELD.id)
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Emoji:
    char: str  # обычный эмодзи-заменитель
    id: str    # custom_emoji_id

    def __str__(self) -> str:
        return f'<tg-emoji emoji-id="{self.id}">{self.char}</tg-emoji>'


SHIELD = Emoji("🛡", "6019328362479097179")
SHIELD_CHECK = Emoji("🛡", "6021868492037298942")
SHIELD_X = Emoji("🛡", "6019548599812103366")
SHIELD_ALERT = Emoji("🛡", "6019158466457769773")
LOCK = Emoji("🔐", "6019568309417023812")
BADGE = Emoji("✅", "6019175208240289774")
WARN = Emoji("⚠️", "6019102674832595118")
TRASH = Emoji("🗑", "6021413766669801212")
MUTE = Emoji("🔇", "6023965819057217444")
PERSON = Emoji("👤", "6024039683904772353")
PERSON_ADD = Emoji("👤", "6021678620123077295")
PEOPLE = Emoji("👥", "6021690418398239007")
PUZZLE = Emoji("🧩", "6024065724291488135")
PLUS = Emoji("➕", "5807642902066634351")
MINUS = Emoji("➖", "5807405618008433289")
TIMER = Emoji("⏱", "5807427071370075099")
GEAR = Emoji("⚙", "6021582331251268218")
MEGAPHONE = Emoji("📣", "6021726637857446455")
HAND = Emoji("🤚", "6021665327199295814")
WAVE = Emoji("👋", "6023985511482268644")
BOLT = Emoji("⚡️", "6023761060786346622")
GAUGE = Emoji("🎛", "6026248173268243634")
LIST = Emoji("📋", "6026092845775985022")
SLIDERS = Emoji("🎛", "6025946567779818123")
ALERT = Emoji("❗️", "5807700854060357972")
BACK = Emoji("⬅️", "5805509901048356965")
CROSS = Emoji("✖️", "5807692706507399432")
INFO = Emoji("ℹ️", "6021620268697393273")
CHAT = Emoji("💬", "6019107055699236857")
CHECKLIST = Emoji("✅", "6026228223145154159")
STOP = Emoji("🛑", "6028583295447472629")
CLOCK = Emoji("⏰", "6035297458907519073")

ALL: tuple[Emoji, ...] = tuple(v for v in globals().values() if isinstance(v, Emoji))
