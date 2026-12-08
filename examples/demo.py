"""Runnable demo: single-dataset check, fix suggestions, batch CSV check.

Run from the repository root:
    PYTHONPATH=src python3 examples/demo.py
"""
from __future__ import annotations

import csv
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from data_quality_checker import (  # noqa: E402
    EnumRule,
    FormatRule,
    NotNullRule,
    QualityChecker,
    RangeRule,
    RegexRule,
    UniqueRule,
    dedupe,
    fill_missing,
    numeric_le,
    strip_lower,
    suggest_fixes,
)

ROWS = [
    {"id": "1", "email": "alice@example.com", "age": "31", "status": "active", "city": "hangzhou", "start": "1", "end": "5"},
    {"id": "2", "email": "", "age": "28", "status": "pending", "city": " HangZhou ", "start": "3", "end": "5"},
    {"id": "2", "email": "bob@example.com", "age": "150", "status": "active", "city": "beijing", "start": "9", "end": "5"},
    {"id": "3", "email": "not-an-email", "age": "44", "status": "unknown", "city": "beijing", "start": "2", "end": "8"},
    {"id": "4", "email": "carol@example.com", "age": "26", "status": "closed", "city": "shanghai", "start": "4", "end": "6"},
]


def build_checker() -> QualityChecker:
    return QualityChecker([
        NotNullRule("email"),
        UniqueRule("id"),
        RangeRule("age", 0, 120),
        EnumRule("status", ["active", "pending", "closed"]),
        RegexRule("email", r"[^@\s]+@[^@\s]+\.[^@\s]+"),
        FormatRule("city", strip_lower, "trimmed lowercase city"),
        numeric_le("start", "end"),
    ])


def main() -> None:
    checker = build_checker()

    print("=== Single dataset check ===")
    report = checker.check(ROWS, source="customers")
    print(report.to_text())

    print()
    print("=== Fix suggestions ===")
    for suggestion in suggest_fixes(report):
        print(
            f"[{suggestion.strategy}] {suggestion.rule_id} on {suggestion.field} "
            f"({suggestion.issue_count} issues): {suggestion.action}"
        )

    print()
    print("=== Apply fixes and re-check ===")
    fixed = dedupe(ROWS, ["id"])
    fixed = fill_missing(fixed, "email", "unknown@example.com")
    fixed_report = checker.check(fixed, source="customers-fixed")
    print(f"Rows after dedupe: {len(fixed)}")
    print(f"Score before fixes: {report.score:.2f} (grade {report.grade})")
    print(f"Score after fixes: {fixed_report.score:.2f} (grade {fixed_report.grade})")
    print(f"Remaining issues: {len(fixed_report.issues)}")

    print()
    print("=== Batch CSV check ===")
    with tempfile.TemporaryDirectory() as tmp:
        first = Path(tmp) / "customers_a.csv"
        second = Path(tmp) / "customers_b.csv"
        for path, rows in ((first, ROWS[:3]), (second, ROWS[3:])):
            with path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=list(ROWS[0].keys()))
                writer.writeheader()
                writer.writerows(rows)
        batch = checker.check_batch([first, second])
        print(batch.to_text())


if __name__ == "__main__":
    main()
