"""Luna: паки для покупки за Telegram Stars и разбор платёжного payload.

Цены — в Stars, количество — в Luna. Значения по умолчанию можно переопределить
переменной окружения LUNA_PACKS: "100:50,210:100,500:225,1000:400,2000:700".
Своя сумма покупается без скидки по курсу 2 Luna = 1 Star.
"""

from __future__ import annotations

import os

DEFAULT_PACKS: tuple[tuple[int, int], ...] = (
    (100, 50),
    (210, 100),
    (500, 225),
    (1000, 400),
    (2000, 700),
)
MAX_PACK = 100_000
CUSTOM_RATE = 2  # Luna за 1 Star
BOT_PRICE = 310


def parse_packs(raw: str | None) -> tuple[tuple[int, int], ...]:
    if not raw:
        return DEFAULT_PACKS
    out: list[tuple[int, int]] = []
    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        try:
            amount_s, stars_s = item.split(":", 1)
            amount, stars = int(amount_s), int(stars_s)
        except ValueError:
            continue
        if 0 < amount <= MAX_PACK and 0 < stars <= MAX_PACK and all(amount != a for a, _ in out):
            out.append((amount, stars))
    return tuple(out) or DEFAULT_PACKS


def packs() -> tuple[tuple[int, int], ...]:
    return parse_packs(os.getenv("LUNA_PACKS"))


def find_pack(amount: int) -> tuple[int, int] | None:
    for pack_amount, stars in packs():
        if pack_amount == amount:
            return pack_amount, stars
    return None


def discount_percent(amount: int, stars: int) -> int:
    """Скидка относительно курса без скидки (2 Luna = 1 Star)."""
    base = amount / CUSTOM_RATE
    if stars >= base:
        return 0
    return round((base - stars) * 100 / base)


def custom_stars(amount: int) -> int | None:
    """Цена своей суммы без скидки: 2 Luna = 1 Star. None — сумма не подходит."""
    if amount < CUSTOM_RATE or amount > MAX_PACK or amount % CUSTOM_RATE:
        return None
    return amount // CUSTOM_RATE


def price_for(amount: int) -> tuple[int, int] | None:
    """(amount, stars) для пакета или своей суммы (без скидки)."""
    pack = find_pack(amount)
    if pack is not None:
        return pack
    stars = custom_stars(amount)
    return (amount, stars) if stars is not None else None


def make_payload(user_id: int, amount: int) -> str:
    return f"luna:{int(amount)}:{int(user_id)}"


def parse_payload(payload: str) -> tuple[int, int] | None:
    """(amount, user_id) или None, если payload не наш."""
    parts = payload.split(":")
    if len(parts) != 3 or parts[0] != "luna":
        return None
    try:
        amount, user_id = int(parts[1]), int(parts[2])
    except ValueError:
        return None
    if amount <= 0 or user_id <= 0:
        return None
    return amount, user_id
