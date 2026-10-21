"""Analytics module for Financial AI Analyzer: ratios, health scores, trends, flags, peers."""

from fin_analyzer.analytics.ratios import (
    RATIO_ALIASES,
    RATIO_DEFS,
    RatioDef,
    RatioValue,
    compute_ratios,
)
from fin_analyzer.analytics.trends import yoy

__all__ = [
    "RATIO_ALIASES",
    "RATIO_DEFS",
    "RatioDef",
    "RatioValue",
    "compute_ratios",
    "yoy",
]
