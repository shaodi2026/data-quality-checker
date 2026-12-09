"""Generate the shared 50,000-row dirty dataset for the tool comparison.

Deterministic (seed 20261210), same dirt mix as benchmarks/bench.py:
missing emails, malformed emails, duplicate ids, out-of-range ages,
unknown statuses, non-canonical cities, inverted start/end ranges.

Usage: python3 benchmarks/compare/gen_data.py [output.csv]
"""
from __future__ import annotations

import csv
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bench import make_dirty_rows  # noqa: E402


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("dirty_50k.csv")
    rows = make_dirty_rows(random.Random(20261210), 50_000)
    with out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {len(rows)} rows to {out}")


if __name__ == "__main__":
    main()
