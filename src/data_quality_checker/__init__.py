"""Data Quality Checker: rule-based quality scoring for tabular data."""

from .engine import QualityChecker
from .fixes import FixSuggestion, clamp_range, dedupe, fill_missing, normalize_field, suggest_fixes
from .report import BatchReport, Report
from .rules import (
    CrossFieldRule,
    EnumRule,
    FormatRule,
    Issue,
    NotNullRule,
    RangeRule,
    RegexRule,
    UniqueRule,
    implies_not_null,
    normalize_date,
    numeric_le,
    strip_lower,
)
from .scorer import DEFAULT_WEIGHTS, grade_for

__version__ = "0.1.0"

__all__ = [
    "BatchReport",
    "CrossFieldRule",
    "DEFAULT_WEIGHTS",
    "EnumRule",
    "FixSuggestion",
    "FormatRule",
    "Issue",
    "NotNullRule",
    "QualityChecker",
    "RangeRule",
    "RegexRule",
    "Report",
    "UniqueRule",
    "__version__",
    "clamp_range",
    "dedupe",
    "fill_missing",
    "grade_for",
    "implies_not_null",
    "normalize_date",
    "normalize_field",
    "numeric_le",
    "strip_lower",
    "suggest_fixes",
]
