"""Scenario 1: gate a CSV load on the quality score.

Writes a small vendor CSV, checks it, and refuses the load when the
score is below grade B — the pattern for pre-load validation in a
pipeline or cron job.

Run: PYTHONPATH=src python3 examples/scenarios/01_csv_load_gate.py
"""
from __future__ import annotations

import csv
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from data_quality_checker import (  # noqa: E402
    EnumRule,
    NotNullRule,
    QualityChecker,
    RangeRule,
    RegexRule,
    UniqueRule,
)

ROWS = [
    {"order_id": "1001", "email": "amy@shop.example", "qty": "2", "status": "paid"},
    {"order_id": "1002", "email": "", "qty": "1", "status": "paid"},
    {"order_id": "1002", "email": "ben@shop.example", "qty": "0", "status": "paid"},
    {"order_id": "1003", "email": "not-an-email", "qty": "5", "status": "shipped"},
    {"order_id": "1004", "email": "cy@shop.example", "qty": "3", "status": "refunded"},
]


def main() -> None:
    checker = QualityChecker([
        NotNullRule("email"),
        UniqueRule("order_id"),
        RangeRule("qty", 1, 1000),
        EnumRule("status", ["paid", "shipped", "cancelled"]),
        RegexRule("email", r"[^@\s]+@[^@\s]+\.[^@\s]+"),
    ])
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "orders.csv"
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(ROWS[0].keys()))
            writer.writeheader()
            writer.writerows(ROWS)
        report = checker.check_csv(path)

    print(report.to_text())
    threshold = 85.0  # grade B
    if report.score >= threshold:
        print(f"LOAD ACCEPTED: score {report.score:.2f} >= {threshold}")
    else:
        print(f"LOAD REJECTED: score {report.score:.2f} < {threshold} "
              f"({len(report.issues)} issues to fix at the source)")


if __name__ == "__main__":
    main()
