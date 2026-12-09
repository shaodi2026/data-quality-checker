"""Scenario 4: vendor intake — rank a folder of CSVs by quality.

Three vendors deliver the same schema. check_directory scores every
file and the batch report ranks them, so intake can accept the clean
feeds and send the dirty one back with evidence.

Run: PYTHONPATH=src python3 examples/scenarios/04_vendor_batch_ranking.py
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

VENDORS = {
    "vendor_a.csv": [
        {"sku": "A1", "email": "a@vendor.example", "price": "10", "state": "in_stock"},
        {"sku": "A2", "email": "b@vendor.example", "price": "20", "state": "in_stock"},
        {"sku": "A3", "email": "c@vendor.example", "price": "30", "state": "sold_out"},
    ],
    "vendor_b.csv": [
        {"sku": "B1", "email": "", "price": "-5", "state": "in_stock"},
        {"sku": "B1", "email": "x@vendor.example", "price": "15", "state": "weird"},
        {"sku": "B2", "email": "not-an-email", "price": "25", "state": "in_stock"},
    ],
    "vendor_c.csv": [
        {"sku": "C1", "email": "p@vendor.example", "price": "12", "state": "in_stock"},
        {"sku": "C2", "email": "", "price": "18", "state": "sold_out"},
        {"sku": "C3", "email": "r@vendor.example", "price": "22", "state": "in_stock"},
    ],
}


def main() -> None:
    checker = QualityChecker([
        NotNullRule("email"),
        UniqueRule("sku"),
        RangeRule("price", 0, 100000),
        EnumRule("state", ["in_stock", "sold_out"]),
        RegexRule("email", r"[^@\s]+@[^@\s]+\.[^@\s]+"),
    ])
    with tempfile.TemporaryDirectory() as tmp:
        for name, rows in VENDORS.items():
            with (Path(tmp) / name).open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
                writer.writeheader()
                writer.writerows(rows)
        batch = checker.check_directory(tmp)

    print(batch.to_text())
    ranked = sorted(batch.reports, key=lambda r: r.score, reverse=True)
    print("\nIntake decision:")
    for report in ranked:
        verdict = "ACCEPT" if report.score >= 85 else "SEND BACK"
        print(f"  {verdict}: {report.source} (score {report.score:.2f}, grade {report.grade})")


if __name__ == "__main__":
    main()
