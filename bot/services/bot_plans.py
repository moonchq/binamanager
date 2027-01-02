"""Тарифы в Luna для одного персонального бота."""

from dataclasses import dataclass

DAY = 86400
EXPIRED = "Подписка закончилась. Продлите её в основном Bina."


@dataclass(frozen=True)
class BotPlan:
    code: str
    label: str
    days: int | None
    price: int
    discount: int = 0

    @property
    def title(self) -> str:
        period = f"{self.label} ({self.days} дней)" if self.days is not None else self.label
        discount = f" · −{self.discount}%" if self.discount else ""
        badge = " · Выгодно" if self.code == "y1" else ""
        return f"{period} · {self.price} Luna{discount}{badge}"


BASE_PLAN = BotPlan("m1", "1 месяц", 30, 99)
PLANS = {
    plan.code: plan
    for plan in (
        BASE_PLAN,
        BotPlan("m3", "3 месяца", 90, 249, 16),
        BotPlan("m6", "6 месяцев", 180, 449, 24),
        BotPlan("y1", "12 месяцев", 365, 799, 33),
        BotPlan("life", "Навсегда", None, 1499),
    )
}


def entitled(until: int | None, now: int) -> bool:
    return until is None or until > now
