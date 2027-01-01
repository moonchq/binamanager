"""Баллы эвристики, не вероятности. Индекс порога хранится в Group."""

THRESHOLDS = (65, 75, 90)
SUSPICIOUS = 50
MIXED_MIN = 95
WEIGHTS = {
    "cta": 35,
    "project": 30,
    "gaming_offer": 40,
    "income": 40,
    "reward": 25,
    "partner": 25,
    "commerce": 30,
    "incentive": 20,
    "button": 25,
    "urgent": 15,
    "masked": 10,
    "link": 5,
    "disclosure": 55,
    "erid": 30,
    "registration": 20,
    "giveaway": 35,
    "service": -40,
    "command": -35,
    "game": -30,
    "info": -30,
    "warning": -35,
    "support": -25,
}
