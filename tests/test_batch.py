import csv
import tempfile
import unittest
from pathlib import Path

from data_quality_checker import NotNullRule, QualityChecker, RangeRule, UniqueRule


def write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


class TestBatch(unittest.TestCase):
    def setUp(self):
        self.checker = QualityChecker(
            [NotNullRule("email"), UniqueRule("id"), RangeRule("age", 0, 120)]
        )
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        write_csv(self.dir / "a.csv", [
            {"id": "1", "email": "a@x.com", "age": "30"},
            {"id": "2", "email": "", "age": "40"},
        ])
        write_csv(self.dir / "b.csv", [
            {"id": "1", "email": "c@x.com", "age": "200"},
            {"id": "1", "email": "d@x.com", "age": "25"},
            {"id": "3", "email": "e@x.com", "age": "50"},
        ])

    def tearDown(self):
        self.tmp.cleanup()

    def test_check_csv(self):
        report = self.checker.check_csv(self.dir / "a.csv")
        self.assertEqual(report.source, "a.csv")
        self.assertEqual(report.row_count, 2)
        self.assertEqual(len(report.issues), 1)
        self.assertEqual(report.issues[0].row_number, 2)

    def test_batch_summary(self):
        batch = self.checker.check_batch([self.dir / "a.csv", self.dir / "b.csv"])
        self.assertEqual(batch.total_rows, 5)
        # a.csv: 1 missing email. b.csv: age 200 out of range + duplicate id.
        self.assertEqual(batch.total_issues, 3)
        self.assertLess(batch.average_score, 100.0)
        text = batch.to_text()
        self.assertIn("Batch: 2 files, 5 rows, 3 issues", text)
        self.assertIn("a.csv", text)
        self.assertIn("b.csv", text)

    def test_directory_scan(self):
        batch = self.checker.check_directory(self.dir)
        self.assertEqual(len(batch.reports), 2)
        self.assertEqual([r.source for r in batch.reports], ["a.csv", "b.csv"])

    def test_row_weighted_average(self):
        batch = self.checker.check_batch([self.dir / "a.csv", self.dir / "b.csv"])
        a, b = batch.reports
        expected = round((a.score * 2 + b.score * 3) / 5, 2)
        self.assertEqual(batch.average_score, expected)

    def test_empty_batch(self):
        batch = self.checker.check_batch([])
        self.assertEqual(batch.total_rows, 0)
        self.assertEqual(batch.average_score, 100.0)


if __name__ == "__main__":
    unittest.main()
