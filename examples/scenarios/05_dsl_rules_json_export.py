"""Scenario 5: rules as a file — DSL in, JSON report out.

Non-programmers maintain the rule file; the pipeline loads it with
QualityChecker.from_dsl_file and stores the JSON report so later runs
can be trend-compared with compare_dicts.

Run: PYTHONPATH=src python3 examples/scenarios/05_dsl_rules_json_export.py
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from data_quality_checker import QualityChecker, compare_dicts  # noqa: E402

RULES = """
rules:
  - type: not_null
    field: email
  - type: unique
    field: id
  - type: range
    field: age
    min: 0
    max: 120
  - type: cross_field
    relation: le
    left: start
    right: end
weights:
  validity: 0.4
"""

BEFORE = [
    {"id": "1", "email": "alice@example.com", "age": "31", "start": "1", "end": "5"},
    {"id": "2", "email": "", "age": "150", "start": "9", "end": "5"},
]
AFTER = [
    {"id": "1", "email": "alice@example.com", "age": "31", "start": "1", "end": "5"},
    {"id": "2", "email": "bob@example.com", "age": "30", "start": "3", "end": "5"},
]


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        rules_path = Path(tmp) / "rules.yaml"
        rules_path.write_text(RULES, encoding="utf-8")
        checker = QualityChecker.from_dsl_file(rules_path)

    print(f"Rules loaded from DSL: {len(checker.rules)}")
    before = checker.check(BEFORE, source="export-before")
    after = checker.check(AFTER, source="export-after")

    stored = json.loads(before.to_json())
    print(f"Stored JSON report: score={stored['score']} grade={stored['grade']} "
          f"issues={len(stored['issues'])} dimensions={sorted(stored['dimension_stats'])}")

    trend = compare_dicts(stored, json.loads(after.to_json()))
    print(f"Trend from stored JSON: {trend.score_before:.2f} -> {trend.score_after:.2f} "
          f"({trend.score_delta:+.2f}), issues {trend.total_issues_before} -> {trend.total_issues_after}")
    print("Improved fields:", [d.field for d in trend.top_improved_fields])


if __name__ == "__main__":
    main()
