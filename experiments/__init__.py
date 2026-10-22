"""Experiments package for Financial AI Analyzer evaluations."""

from check_reference import (
    RefResult,
    RefRow,
    compare,
    load_reference_set,
    run_accuracy_check,
)
from template_report import generate_template_section

__all__ = [
    "RefResult",
    "RefRow",
    "compare",
    "generate_template_section",
    "load_reference_set",
    "run_accuracy_check",
]
