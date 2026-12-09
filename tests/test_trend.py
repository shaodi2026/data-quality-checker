import random
import unittest
from collections import Counter

from data_quality_checker import (
    EnumRule,
    NotNullRule,
    QualityChecker,
    RangeRule,
    RegexRule,
    UniqueRule,
    compare_dicts,
    compare_reports,
    numeric_le,
)

BEFORE_ROWS = [
    {"id": "1", "email": "a@x.com", "age": "31", "status": "active", "start": "1", "end": "5"},
    {"id": "2", "email": "", "age": "28", "status": "pending", "start": "3", "end": "5"},
    {"id": "2", "email": "b@y.com", "age": "150", "status": "active", "start": "9", "end": "5"},
    {"id": "3", "email": "bad", "age": "44", "status": "unknown", "start": "2", "end": "8"},
]

AFTER_ROWS = [
    {"id": "1", "email": "a@x.com", "age": "31", "status": "active", "start": "1", "end": "5"},
    {"id": "2", "email": "d@x.com", "age": "28", "status": "pending", "start": "3", "end": "5"},
    {"id": "5", "email": "b@y.com", "age": "150", "status": "active", "start": "9", "end": "5"},
    {"id": "3", "email": "bad", "age": "44", "status": "unknown", "start": "2", "end": "8"},
    {"id": "6", "email": "also-bad", "age": "999", "status": "new", "start": "1", "end": "2"},
]


def build_checker() -> QualityChecker:
    return QualityChecker([
        NotNullRule("email"),
        UniqueRule("id"),
        RangeRule("age", 0, 120),
        EnumRule("status", ["active", "closed", "pending"]),
        RegexRule("email", r"[^@\s]+@[^@\s]+\.[^@\s]+"),
        numeric_le("start", "end"),
    ])


class TestTrendBasics(unittest.TestCase):
    def setUp(self):
        checker = build_checker()
        self.before = checker.check(BEFORE_ROWS, source="before")
        self.after = checker.check(AFTER_ROWS, source="after")
        self.trend = compare_reports(self.before, self.after)

    def test_score_and_grade_movement(self):
        self.assertEqual(self.trend.score_before, self.before.score)
        self.assertEqual(self.trend.score_after, self.after.score)
        self.assertEqual(
            self.trend.score_delta, round(self.after.score - self.before.score, 2)
        )
        self.assertEqual(self.trend.grade_before, self.before.grade)
        self.assertEqual(self.trend.grade_after, self.after.grade)

    def test_row_and_issue_totals(self):
        self.assertEqual(self.trend.row_count_before, 4)
        self.assertEqual(self.trend.row_count_after, 5)
        self.assertEqual(self.trend.total_issues_before, len(self.before.issues))
        self.assertEqual(self.trend.total_issues_after, len(self.after.issues))
        self.assertEqual(
            self.trend.total_issues_delta,
            len(self.after.issues) - len(self.before.issues),
        )

    def test_dimension_deltas(self):
        by_dim = {d.dimension: d for d in self.trend.dimension_deltas}
        completeness = by_dim["completeness"]
        self.assertEqual(completeness.issues_before, 1)
        self.assertEqual(completeness.issues_after, 0)
        self.assertEqual(completeness.issues_delta, -1)
        self.assertGreater(completeness.score_delta, 0)
        validity = by_dim["validity"]
        # Validity issues: 3 before (range+regex+enum), 6 after (row 5 adds 3 more).
        self.assertEqual(validity.issues_before, 3)
        self.assertEqual(validity.issues_after, 6)
        self.assertEqual(validity.issues_delta, 3)

    def test_rule_deltas_sorted_worst_first(self):
        deltas = [d.delta for d in self.trend.rule_deltas]
        self.assertEqual(deltas, sorted(deltas, reverse=True))
        by_rule = {d.rule_id: d for d in self.trend.rule_deltas}
        self.assertEqual(by_rule["unique:id"].delta, -1)
        self.assertEqual(by_rule["range:age"].delta, 1)
        self.assertEqual(by_rule["regex:email"].delta, 1)

    def test_worsened_and_improved_rule_properties(self):
        self.assertTrue(all(d.delta > 0 for d in self.trend.worsened_rules))
        self.assertTrue(all(d.delta < 0 for d in self.trend.improved_rules))
        self.assertIn("range:age", [d.rule_id for d in self.trend.worsened_rules])
        self.assertIn("not_null:email", [d.rule_id for d in self.trend.improved_rules])

    def test_top_worsened_fields(self):
        worsened = self.trend.top_worsened_fields
        self.assertTrue(all(d.delta > 0 for d in worsened))
        # age 1->2 and status 1->2 worsen; email stays 2->2, id improves.
        self.assertEqual([d.field for d in worsened], ["age", "status"])

    def test_top_improved_fields(self):
        improved = {d.field: d for d in self.trend.top_improved_fields}
        self.assertIn("id", improved)
        self.assertEqual(improved["id"].delta, -1)

    def test_identical_reports_have_zero_deltas(self):
        trend = compare_reports(self.before, self.before)
        self.assertEqual(trend.score_delta, 0.0)
        self.assertEqual(trend.total_issues_delta, 0)
        self.assertTrue(all(d.delta == 0 for d in trend.rule_deltas))
        self.assertEqual(trend.top_worsened_fields, [])
        self.assertEqual(trend.top_improved_fields, [])

    def test_top_n_limiting(self):
        trend = compare_reports(self.before, self.after, top_n=1)
        self.assertLessEqual(len(trend.top_worsened_fields), 1)
        self.assertLessEqual(len(trend.top_improved_fields), 1)

    def test_top_n_zero(self):
        trend = compare_reports(self.before, self.after, top_n=0)
        self.assertEqual(trend.top_worsened_fields, [])
        self.assertEqual(trend.top_improved_fields, [])

    def test_negative_top_n_rejected(self):
        with self.assertRaises(ValueError):
            compare_reports(self.before, self.after, top_n=-1)

    def test_tie_break_by_field_name(self):
        checker = QualityChecker([RangeRule("b", 0, 1), RangeRule("a", 0, 1)])
        before = checker.check([{"a": "0", "b": "0"}])
        after = checker.check([{"a": "9", "b": "9"}, {"a": "9", "b": "9"}])
        trend = compare_reports(before, after)
        self.assertEqual([d.field for d in trend.top_worsened_fields], ["a", "b"])


class TestTrendEdgeCases(unittest.TestCase):
    def test_rule_only_in_after(self):
        checker = build_checker()
        before = checker.check([{"id": "1", "email": "a@x.com", "age": "1",
                                 "status": "active", "start": "1", "end": "2"}])
        after = checker.check([{"id": "1", "email": "a@x.com", "age": "999",
                                "status": "active", "start": "1", "end": "2"}])
        trend = compare_reports(before, after)
        by_rule = {d.rule_id: d for d in trend.rule_deltas}
        self.assertEqual(by_rule["range:age"].issues_before, 0)
        self.assertEqual(by_rule["range:age"].issues_after, 1)
        self.assertEqual(by_rule["range:age"].dimension, "validity")

    def test_dimension_only_in_one_report(self):
        before = QualityChecker([NotNullRule("email")]).check([{"email": ""}])
        after = QualityChecker([RangeRule("age", 0, 1)]).check([{"age": "9"}])
        trend = compare_reports(before, after)
        dims = {d.dimension for d in trend.dimension_deltas}
        self.assertEqual(dims, {"completeness", "validity"})

    def test_composite_field_label_in_field_deltas(self):
        checker = build_checker()
        before = checker.check(BEFORE_ROWS)
        after = checker.check(AFTER_ROWS)
        trend = compare_reports(before, after)
        labels = {d.field for d in trend.field_deltas}
        self.assertIn("start+end", labels)

    def test_empty_reports(self):
        checker = build_checker()
        trend = compare_reports(checker.check([]), checker.check([]))
        self.assertEqual(trend.score_delta, 0.0)
        self.assertEqual(trend.rule_deltas, [])


class TestTrendMarkdown(unittest.TestCase):
    def setUp(self):
        checker = build_checker()
        self.before = checker.check(BEFORE_ROWS, source="before")
        self.after = checker.check(AFTER_ROWS, source="after")
        self.markdown = compare_reports(self.before, self.after).to_markdown()

    def test_markdown_header_and_score_line(self):
        self.assertIn("# Data quality trend: before -> after", self.markdown)
        self.assertIn(
            f"Score: {self.before.score:.2f} (grade {self.before.grade}) -> "
            f"{self.after.score:.2f} (grade {self.after.grade})",
            self.markdown,
        )

    def test_markdown_tables_present(self):
        self.assertIn("## Dimension scores", self.markdown)
        self.assertIn("| Dimension | Score before | Score after | Delta |", self.markdown)
        self.assertIn("## Rule issue changes", self.markdown)
        self.assertIn("| range:age | validity |", self.markdown)
        self.assertIn("## Top worsened fields", self.markdown)
        self.assertIn("## Top improved fields", self.markdown)

    def test_markdown_signed_deltas(self):
        self.assertIn("+1", self.markdown)
        self.assertIn("-1", self.markdown)

    def test_markdown_no_change_sections(self):
        markdown = compare_reports(self.before, self.before).to_markdown()
        self.assertIn("No rule changed its issue count.", markdown)
        self.assertIn("No field got worse.", markdown)
        self.assertIn("No field improved.", markdown)

    def test_markdown_deterministic(self):
        again = compare_reports(self.before, self.after).to_markdown()
        self.assertEqual(again, self.markdown)
        self.assertTrue(self.markdown.endswith("\n"))

    def test_to_dict_shape(self):
        payload = compare_reports(self.before, self.after).to_dict()
        self.assertEqual(payload["before_source"], "before")
        self.assertEqual(payload["after_source"], "after")
        self.assertIn("dimension_deltas", payload)
        self.assertIn("rule_deltas", payload)
        self.assertIn("top_worsened_fields", payload)
        self.assertIn("top_improved_fields", payload)


class TestTrendFromDicts(unittest.TestCase):
    def setUp(self):
        checker = build_checker()
        self.before = checker.check(BEFORE_ROWS, source="before")
        self.after = checker.check(AFTER_ROWS, source="after")

    def test_dicts_match_report_comparison(self):
        from_reports = compare_reports(self.before, self.after)
        from_dicts = compare_dicts(self.before.to_dict(), self.after.to_dict())
        self.assertEqual(from_dicts.score_delta, from_reports.score_delta)
        self.assertEqual(from_dicts.rule_deltas, from_reports.rule_deltas)
        self.assertEqual(from_dicts.field_deltas, from_reports.field_deltas)
        self.assertEqual(from_dicts.dimension_deltas, from_reports.dimension_deltas)
        self.assertEqual(from_dicts.to_markdown(), from_reports.to_markdown())

    def test_legacy_dict_without_dimension_stats(self):
        before = self.before.to_dict()
        after = self.after.to_dict()
        del before["dimension_stats"]
        del after["dimension_stats"]
        trend = compare_dicts(before, after)
        self.assertEqual(trend.score_delta, compare_reports(self.before, self.after).score_delta)
        by_dim = {d.dimension: d for d in trend.dimension_deltas}
        self.assertEqual(by_dim["completeness"].issues_delta, -1)

    def test_missing_key_rejected(self):
        with self.assertRaises(ValueError):
            compare_dicts({"source": "x"}, self.after.to_dict())

    def test_malformed_issue_rejected(self):
        payload = self.after.to_dict()
        payload["issues"] = [{"rule_id": "x"}]
        with self.assertRaises(ValueError):
            compare_dicts(self.before.to_dict(), payload)


def random_rows(rng: random.Random, n: int) -> list[dict[str, object]]:
    return [
        {
            "id": rng.choice(["1", "2", "3", ""]),
            "email": rng.choice(["a@x.com", "bad", "", "c@z.org"]),
            "age": rng.choice(["-5", "0", "25", "121", "abc", ""]),
            "status": rng.choice(["active", "closed", "pending", "unknown", ""]),
            "start": rng.choice(["1", "5", "9", ""]),
            "end": rng.choice(["3", "5", "12", ""]),
        }
        for _ in range(n)
    ]


class TestTrendOracle(unittest.TestCase):
    def test_trend_matches_naive_statistics(self):
        checker = build_checker()
        for seed in range(30):
            rng = random.Random(7000 + seed)
            before = checker.check(random_rows(rng, rng.randint(0, 25)), source="b")
            after = checker.check(random_rows(rng, rng.randint(0, 25)), source="a")
            trend = compare_reports(before, after, top_n=3)

            # Naive recomputation straight from the issue lists.
            rules_b = Counter(i.rule_id for i in before.issues)
            rules_a = Counter(i.rule_id for i in after.issues)
            fields_b = Counter(i.field for i in before.issues)
            fields_a = Counter(i.field for i in after.issues)

            self.assertEqual(trend.total_issues_before, len(before.issues), f"seed={seed}")
            self.assertEqual(trend.total_issues_after, len(after.issues), f"seed={seed}")
            self.assertEqual(
                trend.score_delta, round(after.score - before.score, 2), f"seed={seed}"
            )
            for delta in trend.rule_deltas:
                self.assertEqual(delta.issues_before, rules_b.get(delta.rule_id, 0), f"seed={seed}")
                self.assertEqual(delta.issues_after, rules_a.get(delta.rule_id, 0), f"seed={seed}")
                self.assertEqual(delta.delta, delta.issues_after - delta.issues_before, f"seed={seed}")
            self.assertEqual(
                {d.rule_id for d in trend.rule_deltas},
                set(rules_b) | set(rules_a),
                f"seed={seed}",
            )
            for delta in trend.field_deltas:
                self.assertEqual(delta.issues_before, fields_b.get(delta.field, 0), f"seed={seed}")
                self.assertEqual(delta.issues_after, fields_a.get(delta.field, 0), f"seed={seed}")
            expected_worsened = sorted(
                (
                    (f, fields_a.get(f, 0) - fields_b.get(f, 0))
                    for f in set(fields_a) | set(fields_b)
                    if fields_a.get(f, 0) - fields_b.get(f, 0) > 0
                ),
                key=lambda item: (-item[1], item[0]),
            )[:3]
            self.assertEqual(
                [(d.field, d.delta) for d in trend.top_worsened_fields],
                expected_worsened,
                f"seed={seed}",
            )
            for delta in trend.dimension_deltas:
                stat_b = before.stats.get(delta.dimension)
                stat_a = after.stats.get(delta.dimension)
                self.assertEqual(delta.issues_before, stat_b.issues if stat_b else 0, f"seed={seed}")
                self.assertEqual(delta.issues_after, stat_a.issues if stat_a else 0, f"seed={seed}")
                self.assertEqual(delta.checks_before, stat_b.checks if stat_b else 0, f"seed={seed}")
                self.assertEqual(delta.checks_after, stat_a.checks if stat_a else 0, f"seed={seed}")


if __name__ == "__main__":
    unittest.main()
