"""Scenario 2: client audit — score, fix, prove the improvement.

The data-cleaning service flow: audit a client's export, apply the
suggested repairs, and deliver a Markdown trend report as evidence.

Run: PYTHONPATH=src python3 examples/scenarios/02_client_audit_fix_trend.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from data_quality_checker import (  # noqa: E402
    EnumRule,
    FormatRule,
    NotNullRule,
    QualityChecker,
    RangeRule,
    UniqueRule,
    clamp_range,
    compare_reports,
    dedupe,
    fill_missing,
    normalize_field,
    strip_lower,
    suggest_fixes,
)

ROWS = [
    {"id": "1", "email": "alice@example.com", "age": "31", "status": "active", "city": "hangzhou"},
    {"id": "2", "email": "", "age": "28", "status": "pending", "city": " HangZhou "},
    {"id": "2", "email": "bob@example.com", "age": "150", "status": "active", "city": "beijing"},
    {"id": "3", "email": "carol@example.com", "age": "44", "status": "unknown", "city": "beijing"},
    {"id": "4", "email": "dave@example.com", "age": "26", "status": "closed", "city": "shanghai"},
]


def main() -> None:
    checker = QualityChecker([
        NotNullRule("email"),
        UniqueRule("id"),
        RangeRule("age", 0, 120),
        EnumRule("status", ["active", "pending", "closed"]),
        FormatRule("city", strip_lower, "trimmed lowercase city"),
    ])

    before = checker.check(ROWS, source="client-export")
    print(f"Audit: score {before.score:.2f} (grade {before.grade}), "
          f"{len(before.issues)} issues in {before.row_count} rows")
    for suggestion in suggest_fixes(before):
        print(f"  [{suggestion.strategy}] {suggestion.rule_id}: {suggestion.action}")

    cleaned = dedupe(ROWS, ["id"])
    cleaned = fill_missing(cleaned, "email", "unknown@example.com")
    cleaned = normalize_field(cleaned, "city", "strip_lower")
    cleaned = clamp_range(cleaned, "age", 0, 120)
    # Business decision, not an automatic repair: map the unknown
    # status back to a review state the client agreed on.
    for row in cleaned:
        if row["status"] == "unknown":
            row["status"] = "pending"

    after = checker.check(cleaned, source="client-export-cleaned")
    print(f"\nAfter cleaning: score {after.score:.2f} (grade {after.grade}), "
          f"{len(after.issues)} issues in {after.row_count} rows")
    print("\n--- Trend report (deliverable) ---")
    print(compare_reports(before, after).to_markdown(), end="")


if __name__ == "__main__":
    main()
