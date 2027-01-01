"""Баллы эвристики, не вероятности. Индекс порога хранится в Group."""

THRESHOLDS = (40, 45, 50, 60)
SUSPICIOUS = min(THRESHOLDS)
MIXED_MIN = 95
WEIGHTS = {
    "product_pitch": 25,
    "feature_list": 20,
    "easy_start": 25,
    "group_invite": 25,
    "cta": 35,
    "basic_cta": 10,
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
