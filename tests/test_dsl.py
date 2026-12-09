import random
import tempfile
import unittest
from pathlib import Path

from data_quality_checker import (
    DSLError,
    EnumRule,
    FormatRule,
    NotNullRule,
    QualityChecker,
    RangeRule,
    RegexRule,
    UniqueRule,
    load_checker,
    load_checker_file,
    load_rules,
    load_rules_file,
    numeric_le,
    parse_yaml,
    strip_lower,
)


class TestParserScalars(unittest.TestCase):
    def test_scalar_types(self):
        doc = parse_yaml("a: 1\nb: -2.5\nc: true\nd: false\ne: null\nf: ~\ng: hello\n")
        self.assertEqual(doc["a"], 1)
        self.assertEqual(doc["b"], -2.5)
        self.assertIs(doc["c"], True)
        self.assertIs(doc["d"], False)
        self.assertIsNone(doc["e"])
        self.assertIsNone(doc["f"])
        self.assertEqual(doc["g"], "hello")

    def test_exponent_and_signed_numbers(self):
        doc = parse_yaml("a: 1e3\nb: +7\nc: .5\n")
        self.assertEqual(doc["a"], 1000.0)
        self.assertEqual(doc["b"], 7)
        self.assertEqual(doc["c"], 0.5)

    def test_number_like_strings_stay_strings_when_quoted(self):
        doc = parse_yaml('a: "1"\nb: \'2\'\n')
        self.assertEqual(doc["a"], "1")
        self.assertEqual(doc["b"], "2")

    def test_empty_value_is_null(self):
        doc = parse_yaml("a:\nb: 1\n")
        self.assertIsNone(doc["a"])

    def test_double_quoted_escapes(self):
        doc = parse_yaml('pattern: "[^@\\\\s]+@x"\ntext: "a\\nb \\"q\\""\n')
        self.assertEqual(doc["pattern"], r"[^@\s]+@x")
        self.assertEqual(doc["text"], 'a\nb "q"')

    def test_single_quoted_escape(self):
        doc = parse_yaml("a: 'it''s'\n")
        self.assertEqual(doc["a"], "it's")

    def test_quoted_keys(self):
        doc = parse_yaml('"my key": 1\n')
        self.assertEqual(doc["my key"], 1)


class TestParserStructure(unittest.TestCase):
    def test_nested_mapping(self):
        doc = parse_yaml("weights:\n  validity: 0.4\n  completeness: 0.6\n")
        self.assertEqual(doc["weights"]["validity"], 0.4)
        self.assertEqual(doc["weights"]["completeness"], 0.6)

    def test_block_sequence_of_scalars(self):
        doc = parse_yaml("allowed:\n  - active\n  - closed\n")
        self.assertEqual(list(doc["allowed"]), ["active", "closed"])

    def test_sequence_of_mappings(self):
        doc = parse_yaml("rules:\n  - type: not_null\n    field: email\n  - type: unique\n    field: id\n")
        self.assertEqual(doc["rules"][0]["type"], "not_null")
        self.assertEqual(doc["rules"][0]["field"], "email")
        self.assertEqual(doc["rules"][1]["type"], "unique")

    def test_flow_sequence(self):
        doc = parse_yaml("allowed: [active, pending, closed]\n")
        self.assertEqual(list(doc["allowed"]), ["active", "pending", "closed"])

    def test_flow_sequence_with_quoted_commas(self):
        doc = parse_yaml('allowed: ["a,b", \'c,d\', plain]\n')
        self.assertEqual(list(doc["allowed"]), ["a,b", "c,d", "plain"])

    def test_empty_flow_sequence(self):
        doc = parse_yaml("allowed: []\n")
        self.assertEqual(list(doc["allowed"]), [])

    def test_bare_dash_nested_block(self):
        doc = parse_yaml("items:\n  -\n    a: 1\n  -\n    a: 2\n")
        self.assertEqual(doc["items"][0]["a"], 1)
        self.assertEqual(doc["items"][1]["a"], 2)

    def test_comments_and_blank_lines(self):
        doc = parse_yaml("# header\na: 1  # trailing\n\n# middle\nb: 2\n")
        self.assertEqual(doc["a"], 1)
        self.assertEqual(doc["b"], 2)

    def test_hash_inside_quotes_is_literal(self):
        doc = parse_yaml('a: "x # y"\nb: plain#notcomment\n')
        self.assertEqual(doc["a"], "x # y")
        self.assertEqual(doc["b"], "plain#notcomment")

    def test_document_markers(self):
        doc = parse_yaml("---\na: 1\n...\nb: 2\n")
        self.assertEqual(doc["a"], 1)
        self.assertNotIn("b", doc)

    def test_crlf_line_endings(self):
        doc = parse_yaml("a: 1\r\nb: 2\r\n")
        self.assertEqual(doc["a"], 1)
        self.assertEqual(doc["b"], 2)

    def test_line_tracking(self):
        doc = parse_yaml("a: 1\nb:\n  c: 2\n")
        self.assertEqual(doc.key_lines["a"], 1)
        self.assertEqual(doc.key_lines["b"], 2)
        self.assertEqual(doc["b"].key_lines["c"], 3)


class TestParserErrors(unittest.TestCase):
    def assert_error_line(self, text, line):
        with self.assertRaises(DSLError) as caught:
            parse_yaml(text)
        self.assertEqual(caught.exception.line, line)
        self.assertIn(f"line {line}:", str(caught.exception))

    def test_tab_indentation(self):
        self.assert_error_line("a: 1\n\tb: 2\n", 2)

    def test_duplicate_key(self):
        self.assert_error_line("a: 1\na: 2\n", 2)

    def test_inconsistent_indentation(self):
        self.assert_error_line("a:\n  b: 1\n c: 2\n", 3)

    def test_unterminated_double_quote(self):
        self.assert_error_line('a: "oops\n', 1)

    def test_unterminated_single_quote(self):
        self.assert_error_line("a: 'oops\n", 1)

    def test_trailing_characters_after_quote(self):
        self.assert_error_line('a: "x" y\n', 1)

    def test_flow_mapping_unsupported(self):
        self.assert_error_line("a: {b: 1}\n", 1)

    def test_block_scalar_unsupported(self):
        self.assert_error_line("a: |\n  text\n", 1)

    def test_empty_document(self):
        self.assert_error_line("# only a comment\n", 1)

    def test_mapping_entry_without_colon(self):
        self.assert_error_line("just words\n", 1)

    def test_sequence_item_inside_mapping(self):
        self.assert_error_line("a: 1\n- stray\n", 2)

    def test_nested_flow_collection_unsupported(self):
        self.assert_error_line("a: [[1]]\n", 1)

    def test_flow_sequence_unclosed(self):
        self.assert_error_line("a: [1, 2\n", 1)

    def test_unknown_escape(self):
        self.assert_error_line('a: "x\\qy"\n', 1)


class TestCompileRules(unittest.TestCase):
    def test_not_null(self):
        rules = load_rules("rules:\n  - type: not_null\n    field: email\n")
        self.assertIsInstance(rules[0], NotNullRule)
        self.assertEqual(rules[0].rule_id, "not_null:email")

    def test_unique_single_and_composite(self):
        rules = load_rules(
            "rules:\n  - type: unique\n    field: id\n"
            "  - type: unique\n    fields: [a, b]\n"
        )
        self.assertEqual(rules[0].fields, ("id",))
        self.assertEqual(rules[1].fields, ("a", "b"))
        self.assertEqual(rules[1].rule_id, "unique:a+b")

    def test_unique_fields_block_list(self):
        rules = load_rules(
            "rules:\n  - type: unique\n    fields:\n      - a\n      - b\n"
        )
        self.assertEqual(rules[0].fields, ("a", "b"))

    def test_unique_field_and_fields_rejected(self):
        with self.assertRaises(DSLError):
            load_rules("rules:\n  - type: unique\n    field: id\n    fields: [a]\n")

    def test_range_bounds(self):
        rules = load_rules(
            "rules:\n  - type: range\n    field: age\n    min: 0\n"
            "  - type: range\n    field: score\n    max: 9.5\n"
        )
        self.assertEqual((rules[0].minimum, rules[0].maximum), (0, None))
        self.assertEqual((rules[1].minimum, rules[1].maximum), (None, 9.5))

    def test_range_min_above_max_rejected_with_line(self):
        with self.assertRaises(DSLError) as caught:
            load_rules("rules:\n  - type: range\n    field: age\n    min: 10\n    max: 5\n")
        self.assertEqual(caught.exception.line, 4)

    def test_range_non_numeric_bound_rejected(self):
        with self.assertRaises(DSLError):
            load_rules("rules:\n  - type: range\n    field: age\n    min: zero\n")

    def test_range_without_bounds_rejected(self):
        with self.assertRaises(DSLError):
            load_rules("rules:\n  - type: range\n    field: age\n")

    def test_enum_block_and_flow(self):
        rules = load_rules(
            "rules:\n  - type: enum\n    field: status\n"
            "    allowed:\n      - active\n      - closed\n"
        )
        self.assertEqual(rules[0].allowed, ("active", "closed"))

    def test_enum_empty_allowed_rejected(self):
        with self.assertRaises(DSLError):
            load_rules("rules:\n  - type: enum\n    field: s\n    allowed: []\n")

    def test_regex_invalid_pattern_rejected_with_line(self):
        with self.assertRaises(DSLError) as caught:
            load_rules('rules:\n  - type: regex\n    field: code\n    pattern: "[unclosed"\n')
        self.assertEqual(caught.exception.line, 4)

    def test_format_normalizers(self):
        rules = load_rules(
            "rules:\n  - type: format\n    field: city\n    normalizer: strip_lower\n"
            "  - type: format\n    field: d\n    normalizer: date\n"
            "  - type: format\n    field: code\n    normalizer: upper\n"
        )
        rows = [{"city": " HZ ", "d": "2026/1/5", "code": "ab"}]
        report = QualityChecker(rules).check(rows)
        self.assertEqual(len(report.issues), 3)

    def test_format_unknown_normalizer_rejected(self):
        with self.assertRaises(DSLError):
            load_rules("rules:\n  - type: format\n    field: c\n    normalizer: bogus\n")

    def test_cross_field_numeric_relations(self):
        text = (
            "rules:\n"
            "  - type: cross_field\n    relation: lt\n    left: a\n    right: b\n"
            "  - type: cross_field\n    relation: ge\n    left: c\n    right: d\n"
            "  - type: cross_field\n    relation: ne\n    left: e\n    right: f\n"
        )
        report = QualityChecker(load_rules(text)).check(
            [{"a": "5", "b": "5", "c": "1", "d": "2", "e": "3", "f": "3"}]
        )
        self.assertEqual(
            sorted(i.rule_id for i in report.issues),
            ["ge:c>=d", "lt:a<b", "ne:e!=f"],
        )

    def test_cross_field_non_numeric_is_issue_not_crash(self):
        rules = load_rules(
            "rules:\n  - type: cross_field\n    relation: gt\n"
            "    left: a\n    right: b\n"
        )
        report = QualityChecker(rules).check([{"a": "soon", "b": "5"}])
        self.assertEqual(len(report.issues), 1)

    def test_numeric_le_non_numeric_is_issue_not_crash(self):
        report = QualityChecker([numeric_le("a", "b")]).check(
            [{"a": "n/a", "b": "5"}, {"a": "1", "b": "5"}]
        )
        self.assertEqual([i.row_number for i in report.issues], [1])

    def test_cross_field_implies_not_null(self):
        rules = load_rules(
            "rules:\n  - type: cross_field\n    relation: implies_not_null\n"
            "    when_field: kind\n    when_value: vip\n    then_field: card\n"
        )
        report = QualityChecker(rules).check(
            [{"kind": "vip", "card": ""}, {"kind": "free", "card": ""}]
        )
        self.assertEqual([i.row_number for i in report.issues], [1])

    def test_cross_field_unknown_relation_rejected(self):
        with self.assertRaises(DSLError):
            load_rules(
                "rules:\n  - type: cross_field\n    relation: approx\n"
                "    left: a\n    right: b\n"
            )

    def test_unknown_rule_type_rejected_with_line(self):
        with self.assertRaises(DSLError) as caught:
            load_rules("rules:\n  - type: bogus\n    field: x\n")
        self.assertEqual(caught.exception.line, 2)

    def test_unknown_rule_key_rejected(self):
        with self.assertRaises(DSLError):
            load_rules("rules:\n  - type: not_null\n    filed: email\n")

    def test_missing_required_key_rejected(self):
        with self.assertRaises(DSLError):
            load_rules("rules:\n  - type: not_null\n")

    def test_rule_id_override(self):
        rules = load_rules(
            "rules:\n  - type: not_null\n    field: email\n    id: email_required\n"
        )
        self.assertEqual(rules[0].rule_id, "email_required")

    def test_duplicate_rule_id_rejected(self):
        with self.assertRaises(DSLError):
            load_rules(
                "rules:\n  - type: not_null\n    field: email\n"
                "  - type: not_null\n    field: email\n"
            )

    def test_top_level_unknown_key_rejected(self):
        with self.assertRaises(DSLError):
            load_rules("rulez:\n  - type: not_null\n    field: email\n")

    def test_missing_rules_rejected(self):
        with self.assertRaises(DSLError):
            load_rules("weights:\n  validity: 0.5\n")

    def test_empty_rules_rejected(self):
        with self.assertRaises(DSLError):
            load_rules("rules: []\n")

    def test_non_mapping_rule_rejected(self):
        with self.assertRaises(DSLError):
            load_rules("rules:\n  - just_a_string\n")

    def test_weights_applied(self):
        checker = load_checker(
            "rules:\n  - type: not_null\n    field: email\n"
            "  - type: range\n    field: age\n    min: 0\n    max: 120\n"
            "weights:\n  completeness: 1.0\n  validity: 0.0\n"
            "  uniqueness: 0.0\n  consistency: 0.0\n"
        )
        rows = [{"email": "", "age": "999"}, {"email": "a@x.com", "age": "30"}]
        # Only completeness carries weight: 1 issue / 2 checks -> 50.
        self.assertEqual(checker.check(rows).score, 50.0)

    def test_weights_unknown_dimension_rejected(self):
        with self.assertRaises(DSLError):
            load_checker(
                "rules:\n  - type: not_null\n    field: email\n"
                "weights:\n  bogus: 1.0\n"
            )

    def test_load_from_files(self):
        text = "rules:\n  - type: not_null\n    field: email\n"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rules.yaml"
            path.write_text(text, encoding="utf-8")
            self.assertEqual(len(load_rules_file(path)), 1)
            self.assertEqual(len(load_checker_file(path).rules), 1)
            self.assertEqual(len(QualityChecker.from_dsl_file(path).rules), 1)

    def test_from_dsl_classmethod(self):
        checker = QualityChecker.from_dsl(
            "rules:\n  - type: unique\n    field: id\n"
        )
        self.assertIsInstance(checker.rules[0], UniqueRule)


DSL_TEXT = """
rules:
  - type: not_null
    field: email
  - type: unique
    field: id
  - type: range
    field: age
    min: 0
    max: 120
  - type: enum
    field: status
    allowed: [active, closed, pending]
  - type: regex
    field: email
    pattern: "[^@\\\\s]+@[^@\\\\s]+\\\\.[^@\\\\s]+"
  - type: format
    field: city
    normalizer: strip_lower
    description: canonical format
  - type: cross_field
    relation: le
    left: start
    right: end
"""


def hand_written_checker() -> QualityChecker:
    return QualityChecker([
        NotNullRule("email"),
        UniqueRule("id"),
        RangeRule("age", 0, 120),
        EnumRule("status", ["active", "closed", "pending"]),
        RegexRule("email", r"[^@\s]+@[^@\s]+\.[^@\s]+"),
        FormatRule("city", strip_lower),
        numeric_le("start", "end"),
    ])


class TestDSLEquivalenceOracle(unittest.TestCase):
    def test_dsl_matches_hand_written_on_random_data(self):
        dsl_checker = QualityChecker.from_dsl(DSL_TEXT)
        code_checker = hand_written_checker()
        self.assertEqual(
            [r.rule_id for r in dsl_checker.rules],
            [r.rule_id for r in code_checker.rules],
        )
        for seed in range(30):
            rng = random.Random(5000 + seed)
            rows = [
                {
                    "id": rng.choice(["1", "2", "3", ""]),
                    "email": rng.choice(["a@x.com", "bad", "", "c@z.org"]),
                    "age": rng.choice(["-5", "0", "25", "121", "abc", ""]),
                    "status": rng.choice(["active", "closed", "pending", "unknown", ""]),
                    "city": rng.choice(["hangzhou", " HZ ", "BEIJING", ""]),
                    "start": rng.choice(["1", "5", "9", ""]),
                    "end": rng.choice(["3", "5", "12", ""]),
                }
                for _ in range(rng.randint(0, 30))
            ]
            dsl_report = dsl_checker.check(rows)
            code_report = code_checker.check(rows)
            self.assertEqual(dsl_report.issues, code_report.issues, f"seed={seed}")
            self.assertEqual(dsl_report.score, code_report.score, f"seed={seed}")
            self.assertEqual(
                {d: (s.checks, s.issues) for d, s in dsl_report.stats.items()},
                {d: (s.checks, s.issues) for d, s in code_report.stats.items()},
                f"seed={seed}",
            )

    def test_example_rules_yaml_matches_demo_rules(self):
        examples = Path(__file__).resolve().parents[1] / "examples"
        dsl_checker = QualityChecker.from_dsl_file(examples / "rules.yaml")
        rows = [
            {"id": "1", "email": "a@x.com", "age": "31", "status": "active",
             "city": "hangzhou", "start": "1", "end": "5"},
            {"id": "1", "email": "", "age": "150", "status": "unknown",
             "city": " HZ ", "start": "9", "end": "5"},
        ]
        dsl_report = dsl_checker.check(rows)
        code_report = QualityChecker([
            NotNullRule("email"),
            UniqueRule("id"),
            RangeRule("age", 0, 120),
            EnumRule("status", ["active", "pending", "closed"]),
            RegexRule("email", r"[^@\s]+@[^@\s]+\.[^@\s]+"),
            FormatRule("city", strip_lower, "trimmed lowercase city"),
            numeric_le("start", "end"),
        ]).check(rows)
        self.assertEqual(dsl_report.issues, code_report.issues)
        self.assertEqual(dsl_report.score, code_report.score)


if __name__ == "__main__":
    unittest.main()
