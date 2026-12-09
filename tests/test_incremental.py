import json
import random
import tempfile
import unittest
from pathlib import Path

from data_quality_checker import (
    EnumRule,
    FormatRule,
    NotNullRule,
    PreviousRun,
    QualityChecker,
    RangeRule,
    RegexRule,
    UniqueRule,
    fingerprint_row,
    incremental_check,
    make_snapshot,
    numeric_le,
    strip_lower,
)


def build_checker() -> QualityChecker:
    return QualityChecker([
        NotNullRule("email"),
        UniqueRule("id"),
        RangeRule("age", 0, 120),
        EnumRule("status", ["active", "closed", "pending"]),
        RegexRule("email", r"[^@\s]+@[^@\s]+\.[^@\s]+"),
        FormatRule("city", strip_lower),
        numeric_le("start", "end"),
    ])


BASE_ROWS = [
    {"id": "1", "email": "a@x.com", "age": "31", "status": "active", "city": "hangzhou", "start": "1", "end": "5"},
    {"id": "2", "email": "", "age": "28", "status": "pending", "city": " HZ ", "start": "3", "end": "5"},
    {"id": "2", "email": "b@y.com", "age": "150", "status": "active", "city": "beijing", "start": "9", "end": "5"},
    {"id": "3", "email": "bad", "age": "44", "status": "unknown", "city": "beijing", "start": "2", "end": "8"},
]


class TestFingerprint(unittest.TestCase):
    def test_key_order_irrelevant(self):
        self.assertEqual(
            fingerprint_row({"a": "1", "b": "2"}),
            fingerprint_row({"b": "2", "a": "1"}),
        )

    def test_value_change_changes_fingerprint(self):
        self.assertNotEqual(
            fingerprint_row({"a": "1"}), fingerprint_row({"a": "2"})
        )

    def test_types_distinguished(self):
        prints = {
            fingerprint_row({"a": "1"}),
            fingerprint_row({"a": 1}),
            fingerprint_row({"a": 1.0}),
            fingerprint_row({"a": True}),
            fingerprint_row({"a": None}),
        }
        self.assertEqual(len(prints), 5)

    def test_extra_key_changes_fingerprint(self):
        self.assertNotEqual(
            fingerprint_row({"a": "1"}), fingerprint_row({"a": "1", "b": ""})
        )

    def test_fingerprint_is_sha256_hex(self):
        value = fingerprint_row({"a": "1"})
        self.assertEqual(len(value), 64)
        int(value, 16)  # parses as hex

    def test_no_separator_ambiguity_collisions(self):
        # The encoding must keep these distinct: naive "key=value"
        # joining would conflate them.
        self.assertNotEqual(
            fingerprint_row({"x": "yi1:7"}), fingerprint_row({"xs5:y": 7})
        )
        self.assertNotEqual(
            fingerprint_row({"a": "1", "b": "2"}),
            fingerprint_row({"a": "1b=2"}),
        )
        self.assertNotEqual(
            fingerprint_row({"a": "s3:xyz"}), fingerprint_row({"as3": "xyz"})
        )
        # Same values under different key sets must not collide.
        self.assertNotEqual(fingerprint_row({"a": "1"}), fingerprint_row({"b": "1"}))
        self.assertNotEqual(
            fingerprint_row({"a": "1", "b": "2"}),
            fingerprint_row({"a": "1", "c": "2"}),
        )


class TestSnapshot(unittest.TestCase):
    def setUp(self):
        self.checker = build_checker()
        self.snapshot = make_snapshot(self.checker, BASE_ROWS, source="base")

    def test_snapshot_matches_full_report(self):
        report = self.checker.check(BASE_ROWS, source="base")
        self.assertEqual(self.snapshot.issues, report.issues)
        self.assertEqual(self.snapshot.row_count, 4)
        self.assertEqual(
            self.snapshot.rule_ids, [r.rule_id for r in self.checker.rules]
        )

    def test_save_load_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fingerprints.json"
            self.snapshot.save(path)
            loaded = PreviousRun.load(path)
        self.assertEqual(loaded.fingerprints, self.snapshot.fingerprints)
        self.assertEqual(loaded.row_checks, self.snapshot.row_checks)
        self.assertEqual(
            [i.key() for i in loaded.issues],
            [i.key() for i in self.snapshot.issues],
        )
        self.assertEqual(loaded.source, "base")

    def test_saved_file_has_format_and_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fp.json"
            self.snapshot.save(path)
            payload = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(payload["format"], "dqc-fingerprints")
        self.assertEqual(payload["version"], 1)

    def test_load_rejects_wrong_format(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fp.json"
            path.write_text(json.dumps({"format": "other", "version": 1}))
            with self.assertRaises(ValueError):
                PreviousRun.load(path)

    def test_load_rejects_bad_version(self):
        payload = self.snapshot.to_dict()
        payload["version"] = 99
        with self.assertRaises(ValueError):
            PreviousRun.from_dict(payload)

    def test_load_rejects_invalid_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fp.json"
            path.write_text("{not json")
            with self.assertRaises(ValueError):
                PreviousRun.load(path)

    def test_from_dict_rejects_row_checks_mismatch(self):
        payload = self.snapshot.to_dict()
        payload["row_checks"] = payload["row_checks"][:-1]
        with self.assertRaises(ValueError):
            PreviousRun.from_dict(payload)

    def test_from_dict_rejects_malformed_issue(self):
        payload = self.snapshot.to_dict()
        payload["issues"] = [{"row_number": 1}]
        with self.assertRaises(ValueError):
            PreviousRun.from_dict(payload)

    def test_empty_snapshot(self):
        snapshot = make_snapshot(self.checker, [])
        self.assertEqual(snapshot.row_count, 0)
        result = incremental_check(self.checker, BASE_ROWS, snapshot)
        self.assertEqual(result.new_rows, 4)
        self.assertEqual(result.report.issues, self.checker.check(BASE_ROWS).issues)


class TestIncrementalBasics(unittest.TestCase):
    def setUp(self):
        self.checker = build_checker()
        self.snapshot = make_snapshot(self.checker, BASE_ROWS, source="base")

    def assert_matches_full(self, rows, result):
        full = self.checker.check(rows)
        self.assertEqual(result.report.issues, full.issues)
        self.assertEqual(result.report.score, full.score)
        self.assertEqual(
            {d: (s.checks, s.issues) for d, s in result.report.stats.items()},
            {d: (s.checks, s.issues) for d, s in full.stats.items()},
        )

    def test_no_changes_rechecks_nothing(self):
        result = incremental_check(self.checker, BASE_ROWS, self.snapshot)
        self.assertEqual(result.rows_rechecked, 0)
        self.assertEqual(result.unchanged_rows, 4)
        self.assertEqual(result.new_issues, [])
        self.assertEqual(result.fixed_issues, [])
        self.assertEqual(result.unchanged_issue_count, len(self.snapshot.issues))
        self.assert_matches_full(BASE_ROWS, result)

    def test_fixed_row_reports_fixed_issues(self):
        rows = [dict(r) for r in BASE_ROWS]
        rows[1]["email"] = "dave@example.com"
        rows[1]["city"] = "hangzhou"
        result = incremental_check(self.checker, rows, self.snapshot)
        self.assertEqual(result.changed_rows, 1)
        self.assertEqual(result.rows_rechecked, 1)
        self.assertEqual(
            sorted(i.key() for i in result.fixed_issues),
            [(2, "city", "format:city"), (2, "email", "not_null:email")],
        )
        self.assertEqual(result.new_issues, [])
        self.assert_matches_full(rows, result)

    def test_broken_row_reports_new_issues(self):
        rows = [dict(r) for r in BASE_ROWS]
        rows[0]["age"] = "999"
        result = incremental_check(self.checker, rows, self.snapshot)
        self.assertEqual(
            [i.key() for i in result.new_issues], [(1, "age", "range:age")]
        )
        self.assert_matches_full(rows, result)

    def test_appended_rows(self):
        rows = [dict(r) for r in BASE_ROWS] + [
            {"id": "9", "email": "x@y.com", "age": "20", "status": "active",
             "city": "bj", "start": "1", "end": "2"}
        ]
        result = incremental_check(self.checker, rows, self.snapshot)
        self.assertEqual(result.new_rows, 1)
        self.assertEqual(result.rows_rechecked, 1)
        self.assert_matches_full(rows, result)

    def test_removed_rows(self):
        rows = [dict(r) for r in BASE_ROWS[:3]]
        result = incremental_check(self.checker, rows, self.snapshot)
        self.assertEqual(result.removed_rows, 1)
        # Row 4 carried regex + enum issues; both are now fixed-by-removal.
        self.assertEqual(
            sorted(i.key() for i in result.fixed_issues),
            [(4, "email", "regex:email"), (4, "status", "enum:status")],
        )
        self.assert_matches_full(rows, result)

    def test_all_rows_removed(self):
        result = incremental_check(self.checker, [], self.snapshot)
        self.assertEqual(result.removed_rows, 4)
        self.assertEqual(len(result.fixed_issues), len(self.snapshot.issues))
        self.assertEqual(result.report.score, 100.0)
        self.assert_matches_full([], result)

    def test_middle_insertion_shifts_positions(self):
        inserted = {"id": "7", "email": "n@x.com", "age": "20", "status": "active",
                    "city": "bj", "start": "1", "end": "2"}
        rows = [dict(BASE_ROWS[0]), inserted] + [dict(r) for r in BASE_ROWS[1:]]
        result = incremental_check(self.checker, rows, self.snapshot)
        # Positional identity: rows after the insertion no longer line up.
        self.assertEqual(result.unchanged_rows, 1)
        self.assert_matches_full(rows, result)

    def test_type_change_counts_as_change(self):
        rows = [dict(r) for r in BASE_ROWS]
        rows[0]["age"] = 31  # was "31"
        result = incremental_check(self.checker, rows, self.snapshot)
        self.assertEqual(result.changed_rows, 1)
        self.assert_matches_full(rows, result)

    def test_rule_set_mismatch_rejected(self):
        other = QualityChecker([NotNullRule("email")])
        with self.assertRaises(ValueError):
            incremental_check(other, BASE_ROWS, self.snapshot)

    def test_checker_convenience_methods(self):
        snapshot = self.checker.snapshot(BASE_ROWS)
        result = self.checker.check_incremental(BASE_ROWS, snapshot)
        self.assertEqual(result.rows_rechecked, 0)

    def test_next_snapshot_chaining(self):
        rows_v2 = [dict(r) for r in BASE_ROWS]
        rows_v2[2]["age"] = "50"
        rows_v2[2]["start"] = "1"
        first = incremental_check(self.checker, rows_v2, self.snapshot)
        rows_v3 = [dict(r) for r in rows_v2]
        rows_v3[3]["email"] = "fixed@example.com"
        rows_v3[3]["status"] = "closed"
        second = incremental_check(self.checker, rows_v3, first.next_snapshot())
        self.assert_matches_full(rows_v3, second)
        self.assertEqual(second.changed_rows, 1)
        self.assertEqual(
            sorted(i.key() for i in second.fixed_issues),
            [(4, "email", "regex:email"), (4, "status", "enum:status")],
        )

    def test_to_dict_and_text(self):
        result = incremental_check(self.checker, BASE_ROWS, self.snapshot)
        payload = result.to_dict()
        self.assertEqual(payload["rows"]["unchanged"], 4)
        self.assertEqual(payload["issues"]["total"], len(result.report.issues))
        text = result.to_text()
        self.assertIn("Rows rechecked: 0", text)
        self.assertIn("Quality score:", text)


class TestIncrementalUniqueness(unittest.TestCase):
    def setUp(self):
        self.checker = build_checker()

    def test_changed_row_can_flag_unchanged_row_as_duplicate(self):
        rows = [dict(r) for r in BASE_ROWS]
        rows[2]["id"] = "9"  # remove the original duplicate first
        snapshot = make_snapshot(self.checker, rows)
        rows[0]["id"] = "2"  # now row 2 (unchanged) duplicates row 1
        result = incremental_check(self.checker, rows, snapshot)
        unique_hits = [i.row_number for i in result.report.issues
                       if i.rule_id == "unique:id"]
        self.assertEqual(unique_hits, [2])
        self.assertEqual(result.report.issues, self.checker.check(rows).issues)

    def test_fixing_duplicate_clears_unchanged_row_issue(self):
        snapshot = make_snapshot(self.checker, BASE_ROWS)
        rows = [dict(r) for r in BASE_ROWS]
        rows[1]["id"] = "8"  # row 3 (unchanged) is no longer a duplicate
        result = incremental_check(self.checker, rows, snapshot)
        self.assertIn((3, "id", "unique:id"),
                      [i.key() for i in result.fixed_issues])
        self.assertEqual(result.report.issues, self.checker.check(rows).issues)


def random_rows(rng: random.Random, n: int) -> list[dict[str, object]]:
    return [
        {
            "id": rng.choice(["1", "2", "3", "4", ""]),
            "email": rng.choice(["a@x.com", "bad", "", "c@z.org"]),
            "age": rng.choice(["-5", "0", "25", "121", "abc", ""]),
            "status": rng.choice(["active", "closed", "pending", "unknown", ""]),
            "city": rng.choice(["hangzhou", " HZ ", "BEIJING", ""]),
            "start": rng.choice(["1", "5", "9", ""]),
            "end": rng.choice(["3", "5", "12", ""]),
        }
        for _ in range(n)
    ]


def mutate(rng: random.Random, rows: list[dict[str, object]]) -> list[dict[str, object]]:
    rows = [dict(r) for r in rows]
    for _ in range(rng.randint(0, 6)):
        action = rng.choice(["change", "append", "remove", "insert"])
        if action == "change" and rows:
            row = rng.choice(rows)
            field = rng.choice(list(row.keys()))
            row[field] = rng.choice(["1", "2", "", "a@x.com", "999", "active", " HZ "])
        elif action == "append":
            rows.extend(random_rows(rng, 1))
        elif action == "remove" and rows:
            rows.pop(rng.randrange(len(rows)))
        elif action == "insert":
            rows.insert(rng.randint(0, len(rows)), random_rows(rng, 1)[0])
    return rows


class TestRowChecksConsistency(unittest.TestCase):
    def test_row_checks_sum_matches_evaluate(self):
        checker = build_checker()
        rng = random.Random(31337)
        for seed in range(20):
            rows = random_rows(rng, rng.randint(0, 30))
            for rule in checker.rules:
                self.assertEqual(
                    sum(rule.row_checks(row) for row in rows),
                    rule.evaluate(rows).checks,
                    f"seed={seed} rule={rule.rule_id}",
                )

    def test_checks_column_matches_row_checks(self):
        checker = build_checker()
        rng = random.Random(777)
        rows = random_rows(rng, 50)
        for rule in checker.rules:
            self.assertEqual(
                rule.checks_column(rows),
                [rule.row_checks(row) for row in rows],
                rule.rule_id,
            )

    def test_implies_row_checks(self):
        from data_quality_checker import implies_not_null

        rule = implies_not_null("kind", "vip", "card")
        rows = [{"kind": "vip", "card": ""}, {"kind": "", "card": ""},
                {"kind": "free", "card": "x"}]
        self.assertEqual(
            sum(rule.row_checks(row) for row in rows), rule.evaluate(rows).checks
        )


class TestIncrementalOracle(unittest.TestCase):
    def test_incremental_matches_full_check_on_random_mutations(self):
        checker = build_checker()
        for seed in range(40):
            rng = random.Random(9000 + seed)
            base = random_rows(rng, rng.randint(0, 25))
            snapshot = make_snapshot(checker, base)
            mutated = mutate(rng, base)
            result = incremental_check(checker, mutated, snapshot)
            full = checker.check(mutated)
            self.assertEqual(result.report.issues, full.issues, f"seed={seed}")
            self.assertEqual(result.report.score, full.score, f"seed={seed}")
            self.assertEqual(
                {d: (s.checks, s.issues) for d, s in result.report.stats.items()},
                {d: (s.checks, s.issues) for d, s in full.stats.items()},
                f"seed={seed}",
            )
            # Classification vs brute-force set difference on issue keys.
            previous_keys = {i.key() for i in snapshot.issues}
            current_keys = {i.key() for i in full.issues}
            self.assertEqual(
                {i.key() for i in result.new_issues},
                current_keys - previous_keys,
                f"seed={seed}",
            )
            self.assertEqual(
                {i.key() for i in result.fixed_issues},
                previous_keys - current_keys,
                f"seed={seed}",
            )
            self.assertEqual(
                result.unchanged_issue_count,
                len(current_keys & previous_keys),
                f"seed={seed}",
            )
            # Row accounting vs brute-force fingerprint comparison.
            current_fps = [fingerprint_row(r) for r in mutated]
            overlap = min(len(base), len(mutated))
            expected_unchanged = sum(
                1
                for i in range(overlap)
                if current_fps[i] == snapshot.fingerprints[i].hex()
            )
            self.assertEqual(result.unchanged_rows, expected_unchanged, f"seed={seed}")
            self.assertEqual(
                result.rows_rechecked, len(mutated) - expected_unchanged, f"seed={seed}"
            )
            self.assertEqual(
                result.removed_rows, max(0, len(base) - len(mutated)), f"seed={seed}"
            )

    def test_chained_incremental_matches_full(self):
        checker = build_checker()
        rng = random.Random(4242)
        rows = random_rows(rng, 20)
        snapshot = make_snapshot(checker, rows)
        for step in range(5):
            rows = mutate(rng, rows)
            result = incremental_check(checker, rows, snapshot)
            self.assertEqual(
                result.report.issues, checker.check(rows).issues, f"step={step}"
            )
            snapshot = result.next_snapshot()


if __name__ == "__main__":
    unittest.main()
