"""Data Quality Checker: rule-based quality scoring for tabular data.

Version 2 adds a declarative YAML-style rule DSL, fingerprint-based
incremental validation, and Markdown quality-trend comparison reports.
The version 1 API (rules, scoring, reports, fix helpers, batch CSV
checks) is unchanged.
"""

from .dsl import (
    DSLError,
    compile_rules,
    load_checker,
    load_checker_file,
    load_rules,
    load_rules_file,
    parse_yaml,
)
from .engine import QualityChecker
from .fixes import FixSuggestion, clamp_range, dedupe, fill_missing, normalize_field, suggest_fixes
from .incremental import (
    IncrementalReport,
    PreviousRun,
    fingerprint_row,
    incremental_check,
    make_snapshot,
)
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
from .trend import (
    DimensionDelta,
    FieldDelta,
    RuleDelta,
    TrendReport,
    compare_dicts,
    compare_reports,
)

__version__ = "2.0.0"

__all__ = [
    "BatchReport",
    "CrossFieldRule",
    "DEFAULT_WEIGHTS",
    "DSLError",
    "DimensionDelta",
    "EnumRule",
    "FieldDelta",
    "FixSuggestion",
    "FormatRule",
    "IncrementalReport",
    "Issue",
    "NotNullRule",
    "PreviousRun",
    "QualityChecker",
    "RangeRule",
    "RegexRule",
    "Report",
    "RuleDelta",
    "TrendReport",
    "UniqueRule",
    "__version__",
    "clamp_range",
    "compare_dicts",
    "compare_reports",
    "compile_rules",
    "dedupe",
    "fill_missing",
    "fingerprint_row",
    "grade_for",
    "implies_not_null",
    "incremental_check",
    "load_checker",
    "load_checker_file",
    "load_rules",
    "load_rules_file",
    "make_snapshot",
    "normalize_date",
    "normalize_field",
    "numeric_le",
    "parse_yaml",
    "strip_lower",
    "suggest_fixes",
]
