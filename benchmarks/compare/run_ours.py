"""Subset-task benchmark: data-quality-checker (this package).

Subset tasks on the shared dirty_50k.csv:
  T1 completeness: rows with missing email
  T2 uniqueness:   duplicate id occurrences after the first
  T3 format:       non-missing emails failing the address pattern
  T4 validity:     ages outside [0, 120]
"""
from __future__ import annotations

import csv
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from data_quality_checker import (  # noqa: E402
    NotNullRule,
    QualityChecker,
    RangeRule,
    RegexRule,
    UniqueRule,
)

CSV_PATH = Path(__file__).with_name("dirty_50k.csv")


def main() -> None:
    load_start = time.perf_counter()
    with CSV_PATH.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    load_seconds = time.perf_counter() - load_start

    checker = QualityChecker([
        NotNullRule("email"),
        UniqueRule("id"),
        RegexRule("email", r"[^@\s]+@[^@\s]+\.[^@\s]+"),
        RangeRule("age", 0, 120),
    ])
    best = float("inf")
    report = None
    for _ in range(3):
        started = time.perf_counter()
        report = checker.check(rows, source="dirty_50k")
        best = min(best, time.perf_counter() - started)

    counts = {}
    for issue in report.issues:
        counts[issue.rule_id] = counts.get(issue.rule_id, 0) + 1
    print(json.dumps({
        "tool": "data-quality-checker 2.0.0",
        "rows": len(rows),
        "load_seconds": round(load_seconds, 3),
        "check_seconds_best_of_3": round(best, 3),
        "counts": {
            "T1_missing_email": counts.get("not_null:email", 0),
            "T2_duplicate_id": counts.get("unique:id", 0),
            "T3_bad_email_format": counts.get("regex:email", 0),
            "T4_age_out_of_range": counts.get("range:age", 0),
        },
        "score": report.score,
    }, indent=2))


if __name__ == "__main__":
    main()
