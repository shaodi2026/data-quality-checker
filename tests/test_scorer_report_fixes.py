import json
import unittest

from data_quality_checker import (
    NotNullRule,
    QualityChecker,
    RangeRule,
    UniqueRule,
    clamp_range,
    dedupe,
    fill_missing,
    grade_for,
    normalize_field,
    suggest_fixes,
)
from data_quality_checker.scorer import DimensionStat, normalize_weights, overall_score


class TestScorer(unittest.TestCase):
    def test_grade_boundaries(self):
        self.assertEqual(grade_for(95), "A")
        self.assertEqual(grade_for(94.9), "B")
        self.assertEqual(grade_for(85), "B")
        self.assertEqual(grade_for(70), "C")
        self.assertEqual(grade_for(50), "D")
        self.assertEqual(grade_for(49.9), "F")

    def test_dimension_score_pass_rate(self):
        self.assertEqual(DimensionStat("validity", 10, 2).score, 80.0)
        self.assertEqual(DimensionStat("validity", 0, 0).score, 100.0)

    def test_weighted_overall(self):
        stats = {
            "completeness": DimensionStat("completeness", 10, 0),   # 100
            "validity": DimensionStat("validity", 10, 5),           # 50
        }
        # weights 0.30 / 0.25 renormalized over active dims
        expected = round((0.30 * 100 + 0.25 * 50) / 0.55, 2)
        self.assertEqual(overall_score(stats), expected)

    def test_unchecked_dimensions_excluded(self):
        stats = {"completeness": DimensionStat("completeness", 4, 1)}
        self.assertEqual(overall_score(stats), 75.0)

    def test_custom_weights_validated(self):
        with self.assertRaises(ValueError):
            normalize_weights({"bogus": 1.0})
        with self.assertRaises(ValueError):
            normalize_weights({"validity": -1.0})
        normalized = normalize_weights({"validity": 1.0, "completeness": 0.0,
                                        "uniqueness": 0.0, "consistency": 0.0})
        self.assertAlmostEqual(normalized["validity"], 1.0)

    def test_perfect_data_scores_100(self):
        rows = [{"id": "1", "age": "30"}, {"id": "2", "age": "40"}]
        report = QualityChecker([NotNullRule("id"), UniqueRule("id"),
                                 RangeRule("age", 0, 120)]).check(rows)
        self.assertEqual(report.score, 100.0)
        self.assertEqual(report.grade, "A")


class TestReport(unittest.TestCase):
    def setUp(self):
        rows = [{"id": "1", "age": "200"}, {"id": "1", "age": ""}, {"id": "2", "age": "30"}]
        self.report = QualityChecker(
            [NotNullRule("age"), UniqueRule("id"), RangeRule("age", 0, 120)]
        ).check(rows, source="sample")

    def test_text_contains_locations(self):
        text = self.report.to_text()
        self.assertIn("Source: sample", text)
        self.assertIn("row 1 | age | range:age", text)
        self.assertIn("row 2 | id | unique:id", text)

    def test_json_round_trip(self):
        payload = json.loads(self.report.to_json())
        self.assertEqual(payload["row_count"], 3)
        self.assertEqual(len(payload["issues"]), 3)
        self.assertEqual(payload["issues_by_dimension"]["completeness"], 1)

    def test_issues_sorted_by_row(self):
        rows_seen = [i.row_number for i in self.report.issues]
        self.assertEqual(rows_seen, sorted(rows_seen))


class TestFixes(unittest.TestCase):
    def test_suggestions_grouped_by_rule(self):
        rows = [{"id": "1", "age": ""}, {"id": "1", "age": "999"}]
        report = QualityChecker(
            [NotNullRule("age"), UniqueRule("id"), RangeRule("age", 0, 120)]
        ).check(rows)
        suggestions = {s.rule_id: s for s in suggest_fixes(report)}
        self.assertEqual(suggestions["unique:id"].strategy, "dedupe_keep_first")
        self.assertEqual(suggestions["not_null:age"].strategy, "fill_missing")
        self.assertEqual(suggestions["range:age"].strategy, "clamp_or_quarantine")

    def test_dedupe_keeps_first(self):
        rows = [{"id": "1", "v": "a"}, {"id": "1", "v": "b"}, {"id": "2", "v": "c"}]
        self.assertEqual([r["v"] for r in dedupe(rows, ["id"])], ["a", "c"])

    def test_fill_missing_uses_mode(self):
        rows = [{"city": "hz"}, {"city": ""}, {"city": "hz"}, {"city": "bj"}]
        filled = fill_missing(rows, "city")
        self.assertEqual(filled[1]["city"], "hz")
        self.assertEqual(fill_missing(rows, "city", "unknown")[1]["city"], "unknown")

    def test_normalize_and_clamp(self):
        rows = [{"city": " HangZhou ", "age": "150"}, {"city": "BJ", "age": "-5"}]
        normalized = normalize_field(rows, "city")
        self.assertEqual([r["city"] for r in normalized], ["hangzhou", "bj"])
        clamped = clamp_range(rows, "age", 0, 120)
        self.assertEqual([r["age"] for r in clamped], ["120", "0"])
        with self.assertRaises(ValueError):
            normalize_field(rows, "city", "bogus")

    def test_fixed_data_passes_recheck(self):
        rows = [{"id": "1", "age": "30"}, {"id": "1", "age": ""}, {"id": "2", "age": "40"}]
        checker = QualityChecker([NotNullRule("age"), UniqueRule("id"), RangeRule("age", 0, 120)])
        self.assertLess(checker.check(rows).score, 100.0)
        fixed = fill_missing(dedupe(rows, ["id"]), "age", "30")
        self.assertEqual(checker.check(fixed).score, 100.0)


if __name__ == "__main__":
    unittest.main()
