"""Scenario 3: recurring feed — snapshot once, recheck only changes.

Day 1 takes a fingerprint snapshot and saves it to JSON. Day 2 loads
the snapshot and validates the new delivery incrementally, reporting
exactly which issues are new and which were fixed.

Run: PYTHONPATH=src python3 examples/scenarios/03_incremental_daily_feed.py
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from data_quality_checker import (  # noqa: E402
    EnumRule,
    NotNullRule,
    PreviousRun,
    QualityChecker,
    RangeRule,
    RegexRule,
    UniqueRule,
)

DAY1 = [
    {"id": "1", "email": "alice@example.com", "age": "31", "status": "active"},
    {"id": "2", "email": "", "age": "28", "status": "pending"},
    {"id": "3", "email": "carol@example.com", "age": "150", "status": "active"},
    {"id": "4", "email": "dave@example.com", "age": "26", "status": "closed"},
]


def build_checker() -> QualityChecker:
    return QualityChecker([
        NotNullRule("email"),
        UniqueRule("id"),
        RangeRule("age", 0, 120),
        EnumRule("status", ["active", "pending", "closed"]),
        RegexRule("email", r"[^@\s]+@[^@\s]+\.[^@\s]+"),
    ])


def main() -> None:
    checker = build_checker()

    snapshot = checker.snapshot(DAY1, source="feed-day1")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "fingerprints.json"
        snapshot.save(path)
        restored = PreviousRun.load(path)
    print(f"Day 1 snapshot saved and restored: {len(restored.fingerprints)} row fingerprints")

    day2 = [dict(row) for row in DAY1]
    day2[1]["email"] = "bob@example.com"          # fixed: missing email
    day2[2]["age"] = "44"                          # fixed: out-of-range age
    day2.append({"id": "5", "email": "bad-email", "age": "30", "status": "active"})

    result = checker.check_incremental(day2, restored, source="feed-day2")
    print(result.to_text())
    print(f"Rows rechecked: {result.rows_rechecked} of {len(day2)} "
          f"(unchanged rows reused their day-1 results)")


if __name__ == "__main__":
    main()
