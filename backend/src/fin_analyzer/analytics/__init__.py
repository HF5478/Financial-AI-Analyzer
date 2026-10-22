"""Analytics module for Financial AI Analyzer: ratios, health scores, trends, flags, peers."""

from fin_analyzer.analytics.flags import RedFlag, detect_flags
from fin_analyzer.analytics.ratios import (
    RATIO_ALIASES,
    RATIO_DEFS,
    RatioDef,
    RatioValue,
    compute_ratios,
)
from fin_analyzer.analytics.scores import (
    ScoreResult,
    altman_z2,
    beneish_m,
    compute_scores,
    piotroski_f,
)
from fin_analyzer.analytics.trends import yoy

__all__ = [
    "RATIO_ALIASES",
    "RATIO_DEFS",
    "RatioDef",
    "RatioValue",
    "RedFlag",
    "ScoreResult",
    "altman_z2",
    "beneish_m",
    "compute_ratios",
    "compute_scores",
    "detect_flags",
    "piotroski_f",
    "yoy",
]
