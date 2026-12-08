"""Actionable fix suggestions and deterministic fix application."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Sequence

from .report import Report
from .rules import Row, is_missing, normalize_date, strip_lower


@dataclass(frozen=True)
class FixSuggestion:
    rule_id: str
    dimension: str
    field: str
    issue_count: int
    strategy: str
    action: str


def suggest_fixes(report: Report) -> list[FixSuggestion]:
    """Group issues by rule and emit one executable suggestion per group."""
    groups: dict[tuple[str, str, str], int] = Counter()
    for issue in report.issues:
        groups[(issue.rule_id, issue.dimension, issue.field)] += 1

    suggestions: list[FixSuggestion] = []
    for (rule_id, dimension, field), count in sorted(groups.items()):
        strategy, action = _strategy_for(rule_id, dimension, field)
        suggestions.append(
            FixSuggestion(rule_id, dimension, field, count, strategy, action)
        )
    return suggestions


def _strategy_for(rule_id: str, dimension: str, field: str) -> tuple[str, str]:
    if rule_id.startswith("unique:"):
        return (
            "dedupe_keep_first",
            f"Drop later duplicates of {field}, keep the first occurrence; "
            "log dropped row numbers for audit.",
        )
    if rule_id.startswith("not_null:"):
        return (
            "fill_missing",
            f"Fill missing {field} with the column mode (categorical) or median "
            "(numeric), or a documented default; flag imputed rows.",
        )
    if rule_id.startswith("format:"):
        return (
            "normalize_format",
            f"Rewrite {field} to its canonical form (trim, case-fold, ISO dates) "
            "before loading downstream.",
        )
    if rule_id.startswith("range:"):
        return (
            "clamp_or_quarantine",
            f"Quarantine out-of-range {field} rows for source review; clamp only "
            "when the business rule allows it, never silently.",
        )
    if rule_id.startswith("enum:"):
        return (
            "map_to_allowed",
            f"Map near-miss {field} values to the allowed set via a lookup table; "
            "send unmapped values back to the source system.",
        )
    if rule_id.startswith("regex:"):
        return (
            "repair_pattern",
            f"Repair {field} formatting (strip separators/spaces) and re-validate; "
            "reject values that still fail the pattern.",
        )
    if dimension == "consistency":
        return (
            "fix_at_source",
            f"Correct the conflicting fields in {field} at the source; cross-field "
            "conflicts usually indicate an upstream join or entry error.",
        )
    return (
        "manual_review",
        f"Review {field} rows flagged by {rule_id} and fix at the source.",
    )


def dedupe(rows: Sequence[Row], fields: Sequence[str]) -> list[Row]:
    """Keep the first row per key; rows with a fully missing key are kept."""
    seen: set[tuple[object, ...]] = set()
    kept: list[Row] = []
    for row in rows:
        key = tuple(row.get(f) for f in fields)
        if all(is_missing(v) for v in key):
            kept.append(dict(row))
            continue
        if key in seen:
            continue
        seen.add(key)
        kept.append(dict(row))
    return kept


def fill_missing(rows: Sequence[Row], field: str, value: object = None) -> list[Row]:
    """Fill missing values; default fill is the column mode (most frequent)."""
    if value is None:
        present = [r.get(field) for r in rows if not is_missing(r.get(field))]
        if not present:
            return [dict(r) for r in rows]
        value = Counter(present).most_common(1)[0][0]
    result: list[Row] = []
    for row in rows:
        copied = dict(row)
        if is_missing(copied.get(field)):
            copied[field] = value
        result.append(copied)
    return result


def normalize_field(rows: Sequence[Row], field: str, kind: str = "strip_lower") -> list[Row]:
    """Normalize a text field: 'strip_lower' or 'date' canonical forms."""
    normalizers = {"strip_lower": strip_lower, "date": normalize_date}
    if kind not in normalizers:
        raise ValueError(f"unknown normalization kind: {kind}")
    normalizer = normalizers[kind]
    result: list[Row] = []
    for row in rows:
        copied = dict(row)
        value = copied.get(field)
        if not is_missing(value):
            copied[field] = normalizer(str(value))
        result.append(copied)
    return result


def clamp_range(rows: Sequence[Row], field: str, minimum: float, maximum: float) -> list[Row]:
    """Clamp numeric values into [minimum, maximum]; non-numeric kept as-is."""
    result: list[Row] = []
    for row in rows:
        copied = dict(row)
        value = copied.get(field)
        if not is_missing(value):
            try:
                number = float(str(value).strip())
            except ValueError:
                result.append(copied)
                continue
            clamped = min(max(number, minimum), maximum)
            copied[field] = _format_number(clamped, value)
        result.append(copied)
    return result


def _format_number(number: float, original: object) -> object:
    if isinstance(original, (int, float)):
        return number if isinstance(original, float) else int(number)
    return str(int(number)) if number == int(number) else str(number)
