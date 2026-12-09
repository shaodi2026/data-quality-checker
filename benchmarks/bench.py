"""Performance benchmark: full check vs incremental check on 50k dirty rows.

Run from the repository root:
    PYTHONPATH=src python3 benchmarks/bench.py

The dataset is generated deterministically (fixed seed) with a realistic
mix of dirt: missing emails, duplicate ids, out-of-range ages, unknown
statuses, malformed emails, non-canonical cities, and inverted ranges.
The incremental run changes 1% of the rows (500 of 50,000) and appends
100 new rows, then validates against the snapshot of the original data.
Timings are best-of-3 wall-clock seconds on the machine running this
script.
"""
from __future__ import annotations

import random
import sys
import time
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
    numeric_le,
    strip_lower,
)

ROW_COUNT = 50_000
CHANGED_ROWS = 500
APPENDED_ROWS = 100


def make_dirty_rows(rng: random.Random, n: int, id_offset: int = 0) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for i in range(n):
        row_id = id_offset + i
        if rng.random() < 0.02:  # 2% duplicate ids
            row_id = id_offset + rng.randint(0, max(0, i - 1))
        email = f"user{row_id}@example.com"
        roll = rng.random()
        if roll < 0.03:
            email = ""
        elif roll < 0.05:
            email = "not-an-email"
        age = str(rng.randint(0, 120))
        if rng.random() < 0.02:
            age = str(rng.choice([-5, 150, 999]))
        status = rng.choice(["active", "pending", "closed"])
        if rng.random() < 0.02:
            status = "unknown"
        city = rng.choice(["hangzhou", "beijing", "shanghai", "shenzhen"])
        if rng.random() < 0.03:
            city = " " + city.title() + " "
        start = rng.randint(0, 50)
        end = start + rng.randint(0, 50)
        if rng.random() < 0.02:
            start, end = end + 1, start
        rows.append(
            {
                "id": str(row_id),
                "email": email,
                "age": age,
                "status": status,
                "city": city,
                "start": str(start),
                "end": str(end),
            }
        )
    return rows


def build_checker() -> QualityChecker:
    return QualityChecker([
        NotNullRule("email"),
        UniqueRule("id"),
        RangeRule("age", 0, 120),
        EnumRule("status", ["active", "pending", "closed"]),
        RegexRule("email", r"[^@\s]+@[^@\s]+\.[^@\s]+"),
        FormatRule("city", strip_lower),
        numeric_le("start", "end"),
    ])


def build_heavy_checker() -> QualityChecker:
    """A wider rule set: more regex/format work per row, where skipping
    unchanged rows pays off most."""
    return QualityChecker([
        NotNullRule("email"),
        NotNullRule("id"),
        NotNullRule("city"),
        UniqueRule("id"),
        UniqueRule(["email", "city"]),
        RangeRule("age", 0, 120),
        RangeRule("start", 0, 100),
        RangeRule("end", 0, 100),
        EnumRule("status", ["active", "pending", "closed"]),
        EnumRule("city", ["hangzhou", "beijing", "shanghai", "shenzhen"]),
        RegexRule("email", r"[^@\s]+@[^@\s]+\.[^@\s]+"),
        RegexRule("id", r"\d+"),
        RegexRule("age", r"\d{1,3}"),
        FormatRule("city", strip_lower),
        FormatRule("status", strip_lower),
        numeric_le("start", "end"),
    ])


def best_of_3(fn) -> float:
    best = float("inf")
    for _ in range(3):
        started = time.perf_counter()
        fn()
        best = min(best, time.perf_counter() - started)
    return best


def main() -> None:
    rng = random.Random(20261210)
    checker = build_checker()

    started = time.perf_counter()
    rows = make_dirty_rows(rng, ROW_COUNT)
    generation = time.perf_counter() - started

    full_seconds = best_of_3(lambda: checker.check(rows, source="bench"))
    report = checker.check(rows, source="bench")

    snapshot_seconds = best_of_3(lambda: checker.snapshot(rows, source="bench"))
    snapshot = checker.snapshot(rows, source="bench")

    updated = [dict(row) for row in rows]
    for index in rng.sample(range(ROW_COUNT), CHANGED_ROWS):
        updated[index]["age"] = str(rng.randint(0, 120))
        updated[index]["email"] = f"fixed{index}@example.com"
    updated.extend(make_dirty_rows(rng, APPENDED_ROWS, id_offset=ROW_COUNT))

    incremental_seconds = best_of_3(
        lambda: checker.check_incremental(updated, snapshot, source="bench-v2")
    )
    incremental = checker.check_incremental(updated, snapshot, source="bench-v2")
    full_updated = checker.check(updated, source="bench-v2")
    assert incremental.report.issues == full_updated.issues
    assert incremental.report.score == full_updated.score

    print(f"Dataset: {ROW_COUNT} dirty rows (generated in {generation:.2f}s)")
    print(f"Full check:        {full_seconds:.3f}s  "
          f"({ROW_COUNT / full_seconds:,.0f} rows/s, {len(report.issues)} issues, "
          f"score {report.score:.2f})")
    print(f"Snapshot (full + fingerprints): {snapshot_seconds:.3f}s")
    print(f"Incremental check: {incremental_seconds:.3f}s  "
          f"({incremental.rows_rechecked} of {len(updated)} rows rechecked, "
          f"{len(incremental.new_issues)} new issues, "
          f"{len(incremental.fixed_issues)} fixed)")
    print(f"Incremental speedup vs full check of updated data: "
          f"{best_of_3(lambda: checker.check(updated, source='bench-v2')) / incremental_seconds:.1f}x")
    print("Incremental result verified identical to full check: yes")

    print()
    print("Heavy rule set (16 rules):")
    heavy = build_heavy_checker()
    heavy_full = best_of_3(lambda: heavy.check(updated, source="bench-v2"))
    heavy_snapshot = heavy.snapshot(rows, source="bench")
    heavy_incremental_seconds = best_of_3(
        lambda: heavy.check_incremental(updated, heavy_snapshot, source="bench-v2")
    )
    heavy_incremental = heavy.check_incremental(updated, heavy_snapshot, source="bench-v2")
    assert heavy_incremental.report.issues == heavy.check(updated).issues
    print(f"Full check:        {heavy_full:.3f}s  "
          f"({len(updated) / heavy_full:,.0f} rows/s)")
    print(f"Incremental check: {heavy_incremental_seconds:.3f}s  "
          f"({heavy_incremental.rows_rechecked} of {len(updated)} rows rechecked)")
    print(f"Incremental speedup: {heavy_full / heavy_incremental_seconds:.1f}x")
    print("Incremental result verified identical to full check: yes")


if __name__ == "__main__":
    main()
