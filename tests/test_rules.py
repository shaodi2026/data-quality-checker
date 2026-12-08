import unittest

from data_quality_checker import (
    EnumRule,
    FormatRule,
    NotNullRule,
    QualityChecker,
    RangeRule,
    RegexRule,
    UniqueRule,
    implies_not_null,
    normalize_date,
    numeric_le,
    strip_lower,
)


class TestCompleteness(unittest.TestCase):
    def test_not_null_flags_none_and_blank(self):
        rows = [{"email": "a@x.com"}, {"email": ""}, {"email": None}, {"email": "  "}, {"email": "b@x.com"}]
        report = QualityChecker([NotNullRule("email")]).check(rows)
        self.assertEqual([i.row_number for i in report.issues], [2, 3, 4])
        self.assertEqual(report.stats["completeness"].checks, 5)

    def test_missing_key_counts_as_missing(self):
        report = QualityChecker([NotNullRule("email")]).check([{"name": "x"}])
        self.assertEqual(len(report.issues), 1)


class TestUniqueness(unittest.TestCase):
    def test_duplicates_after_first_flagged(self):
        rows = [{"id": "1"}, {"id": "2"}, {"id": "1"}, {"id": "1"}, {"id": "3"}]
        report = QualityChecker([UniqueRule("id")]).check(rows)
        self.assertEqual([i.row_number for i in report.issues], [3, 4])

    def test_composite_key(self):
        rows = [{"a": "1", "b": "x"}, {"a": "1", "b": "y"}, {"a": "1", "b": "x"}]
        report = QualityChecker([UniqueRule(["a", "b"])]).check(rows)
        self.assertEqual([i.row_number for i in report.issues], [3])

    def test_missing_keys_skipped(self):
        rows = [{"id": ""}, {"id": ""}, {"id": "1"}]
        report = QualityChecker([UniqueRule("id")]).check(rows)
        self.assertEqual(report.issues, [])
        self.assertEqual(report.stats["uniqueness"].checks, 1)


class TestValidity(unittest.TestCase):
    def test_range_bounds_inclusive(self):
        rows = [{"age": "0"}, {"age": "120"}, {"age": "-1"}, {"age": "121"}, {"age": "abc"}, {"age": ""}]
        report = QualityChecker([RangeRule("age", 0, 120)]).check(rows)
        self.assertEqual([i.row_number for i in report.issues], [3, 4, 5])
        self.assertEqual(report.stats["validity"].checks, 5)

    def test_enum(self):
        rows = [{"status": "active"}, {"status": "paused"}, {"status": ""}]
        report = QualityChecker([EnumRule("status", ["active", "closed"])]).check(rows)
        self.assertEqual([i.row_number for i in report.issues], [2])

    def test_regex_fullmatch(self):
        rows = [{"code": "AB12"}, {"code": "AB123"}, {"code": "ab12"}]
        report = QualityChecker([RegexRule("code", r"[A-Z]{2}\d{2}")]).check(rows)
        self.assertEqual([i.row_number for i in report.issues], [2, 3])


class TestConsistency(unittest.TestCase):
    def test_format_rule_flags_noncanonical(self):
        rows = [{"city": "hangzhou"}, {"city": " HangZhou "}, {"city": "beijing"}]
        report = QualityChecker([FormatRule("city", strip_lower)]).check(rows)
        self.assertEqual([i.row_number for i in report.issues], [2])
        self.assertEqual(report.issues[0].dimension, "consistency")

    def test_date_normalizer(self):
        self.assertEqual(normalize_date("2026/1/5"), "2026-01-05")
        self.assertEqual(normalize_date("2026.12.31"), "2026-12-31")
        rows = [{"d": "2026-01-05"}, {"d": "2026/01/05"}]
        report = QualityChecker([FormatRule("d", normalize_date)]).check(rows)
        self.assertEqual([i.row_number for i in report.issues], [2])

    def test_numeric_le_cross_field(self):
        rows = [{"start": "1", "end": "5"}, {"start": "9", "end": "5"}, {"start": "", "end": "5"}]
        report = QualityChecker([numeric_le("start", "end")]).check(rows)
        self.assertEqual([i.row_number for i in report.issues], [2])
        self.assertEqual(report.stats["consistency"].checks, 2)

    def test_implies_not_null(self):
        rows = [
            {"kind": "vip", "card": "V1"},
            {"kind": "vip", "card": ""},
            {"kind": "free", "card": ""},
        ]
        report = QualityChecker([implies_not_null("kind", "vip", "card")]).check(rows)
        self.assertEqual([i.row_number for i in report.issues], [2])
        self.assertEqual(report.issues[0].field, "card")


class TestIssueLocation(unittest.TestCase):
    def test_issue_carries_row_field_rule_actual(self):
        rows = [{"age": "200"}]
        report = QualityChecker([RangeRule("age", 0, 120)]).check(rows)
        issue = report.issues[0]
        self.assertEqual(issue.row_number, 1)
        self.assertEqual(issue.field, "age")
        self.assertEqual(issue.rule_id, "range:age")
        self.assertEqual(issue.actual_value, "200")

    def test_empty_rules_rejected(self):
        with self.assertRaises(ValueError):
            QualityChecker([])


if __name__ == "__main__":
    unittest.main()
