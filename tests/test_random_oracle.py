"""Randomized oracle tests: engine output vs brute-force reference.

For seeded random datasets, issue hit-sets and scores computed by the
library must exactly match an independent brute-force reimplementation
written directly in this file.
"""
import random
import re
import unittest

from data_quality_checker import (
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
from data_quality_checker.scorer import DEFAULT_WEIGHTS

EMAIL_RE = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
STATUSES = ["active", "closed", "pending"]


def make_rows(rng: random.Random, n: int) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for _ in range(n):
        rows.append({
            "id": rng.choice(["1", "2", "3", "4", "5", ""]),
            "email": rng.choice(["a@x.com", "b@y.com", "not-an-email", "", "c@z.org"]),
            "age": rng.choice(["-5", "0", "25", "60", "121", "abc", ""]),
            "status": rng.choice(STATUSES + ["unknown", ""]),
            "city": rng.choice(["hangzhou", " HangZhou ", "BEIJING", "beijing", ""]),
            "start": rng.choice(["1", "5", "9", ""]),
            "end": rng.choice(["3", "5", "12", ""]),
        })
    return rows


def missing(value: object) -> bool:
    return value is None or (isinstance(value, str) and value.strip() == "")


def brute_force(rows: list[dict[str, object]]) -> tuple[set[tuple[int, str, str]], dict[str, tuple[int, int]]]:
    """Return (issue hit-set, {dimension: (checks, issues)}) by brute force."""
    hits: set[tuple[int, str, str]] = set()
    stats: dict[str, list[int]] = {d: [0, 0] for d in DEFAULT_WEIGHTS}

    def record(dim: str, row_no: int, field: str, rule: str, bad: bool) -> None:
        stats[dim][0] += 1
        if bad:
            stats[dim][1] += 1
            hits.add((row_no, field, rule))

    seen_ids: set[object] = set()
    for idx, row in enumerate(rows, start=1):
        # completeness: email not null
        record("completeness", idx, "email", "not_null:email", missing(row["email"]))
        # uniqueness: id (missing keys skipped, not counted as checks)
        if not missing(row["id"]):
            record("uniqueness", idx, "id", "unique:id", row["id"] in seen_ids)
            seen_ids.add(row["id"])
        # validity: age range 0..120 (missing skipped)
        if not missing(row["age"]):
            try:
                age = float(str(row["age"]))
                bad = age < 0 or age > 120
            except ValueError:
                bad = True
            record("validity", idx, "age", "range:age", bad)
        # validity: status enum (missing skipped)
        if not missing(row["status"]):
            record("validity", idx, "status", "enum:status", row["status"] not in STATUSES)
        # validity: email regex (missing skipped)
        if not missing(row["email"]):
            record("validity", idx, "email", "regex:email",
                   EMAIL_RE.fullmatch(str(row["email"])) is None)
        # consistency: city canonical strip+lower (missing skipped)
        if not missing(row["city"]):
            record("consistency", idx, "city", "format:city",
                   strip_lower(str(row["city"])) != str(row["city"]))
        # consistency: start <= end (skipped when either missing)
        if not missing(row["start"]) and not missing(row["end"]):
            record("consistency", idx, "start+end", "le:start<=end",
                   float(str(row["start"])) > float(str(row["end"])))
    return hits, {d: (v[0], v[1]) for d, v in stats.items()}


def brute_score(stats: dict[str, tuple[int, int]]) -> float:
    active = {d: v for d, v in stats.items() if v[0] > 0}
    if not active:
        return 100.0
    weight_sum = sum(DEFAULT_WEIGHTS[d] for d in sorted(active))
    total = 0.0
    for dim in sorted(active):
        checks, issues = active[dim]
        dim_score = 100.0 * (1.0 - issues / checks)
        total += DEFAULT_WEIGHTS[dim] * dim_score
    return round(total / weight_sum, 2)


def build_checker() -> QualityChecker:
    return QualityChecker([
        NotNullRule("email"),
        UniqueRule("id"),
        RangeRule("age", 0, 120),
        EnumRule("status", STATUSES),
        RegexRule("email", r"[^@\s]+@[^@\s]+\.[^@\s]+"),
        FormatRule("city", strip_lower),
        numeric_le("start", "end"),
    ])


class TestRandomOracle(unittest.TestCase):
    def test_hit_sets_and_scores_match_brute_force(self):
        checker = build_checker()
        for seed in range(30):
            rng = random.Random(seed)
            rows = make_rows(rng, rng.randint(0, 40))
            report = checker.check(rows)
            expected_hits, expected_stats = brute_force(rows)
            actual_hits = {issue.key() for issue in report.issues}
            self.assertEqual(actual_hits, expected_hits, f"seed={seed}")
            self.assertEqual(len(report.issues), len(expected_hits), f"seed={seed}")
            for dim, (checks, issues) in expected_stats.items():
                if checks == 0 and dim not in report.stats:
                    continue
                self.assertEqual(report.stats[dim].checks, checks, f"seed={seed} dim={dim}")
                self.assertEqual(report.stats[dim].issues, issues, f"seed={seed} dim={dim}")
            self.assertEqual(report.score, brute_score(expected_stats), f"seed={seed}")

    def test_dedupe_oracle(self):
        from data_quality_checker import dedupe

        for seed in range(20):
            rng = random.Random(1000 + seed)
            rows = [{"id": rng.choice(["1", "2", "3", ""]), "n": str(i)} for i in range(25)]
            expected: list[dict[str, object]] = []
            seen: set[object] = set()
            for row in rows:
                if missing(row["id"]):
                    expected.append(row)
                elif row["id"] not in seen:
                    seen.add(row["id"])
                    expected.append(row)
            self.assertEqual(dedupe(rows, ["id"]), expected, f"seed={seed}")

    def test_score_monotonic_when_issues_fixed(self):
        rng = random.Random(42)
        rows = make_rows(rng, 30)
        checker = build_checker()
        before = checker.check(rows).score
        cleaned = [dict(r) for r in rows]
        for row in cleaned:
            if missing(row["email"]):
                row["email"] = "fixed@example.com"
        after = checker.check(cleaned).score
        self.assertGreaterEqual(after, before)


if __name__ == "__main__":
    unittest.main()
