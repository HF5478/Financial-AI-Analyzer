"""Experiments package for Financial AI Analyzer evaluations."""

from check_reference import (
    RefResult,
    RefRow,
    compare,
    load_reference_set,
    run_accuracy_check,
)

__all__ = [
    "RefResult",
    "RefRow",
    "compare",
    "load_reference_set",
    "run_accuracy_check",
]
