"""QualityChecker: run rules over rows or CSV files, singly or in batch."""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Sequence

from .report import BatchReport, Report
from .rules import Row, Rule
from .scorer import DimensionStat


class QualityChecker:
    def __init__(
        self,
        rules: Sequence[Rule],
        weights: dict[str, float] | None = None,
    ) -> None:
        if not rules:
            raise ValueError("at least one rule is required")
        self.rules = list(rules)
        self.weights = weights

    def check(self, rows: Sequence[Row], source: str = "<memory>") -> Report:
        materialized = [dict(r) for r in rows]
        issues = []
        checks: dict[str, int] = {}
        issue_counts: dict[str, int] = {}
        for rule in self.rules:
            result = rule.evaluate(materialized)
            issues.extend(result.issues)
            checks[rule.dimension] = checks.get(rule.dimension, 0) + result.checks
            issue_counts[rule.dimension] = (
                issue_counts.get(rule.dimension, 0) + len(result.issues)
            )
        issues.sort(key=lambda i: (i.row_number, i.field, i.rule_id))
        stats = {
            dim: DimensionStat(dim, total, issue_counts.get(dim, 0))
            for dim, total in checks.items()
        }
        return Report(
            source=source,
            row_count=len(materialized),
            issues=issues,
            stats=stats,
            weights=self.weights,
        )

    def check_csv(self, path: str | Path, encoding: str = "utf-8") -> Report:
        file_path = Path(path)
        with file_path.open(newline="", encoding=encoding) as handle:
            reader = csv.DictReader(handle)
            rows: list[Row] = [dict(row) for row in reader]
        return self.check(rows, source=file_path.name)

    def check_batch(self, paths: Sequence[str | Path]) -> BatchReport:
        return BatchReport(reports=[self.check_csv(p) for p in paths])

    def check_directory(self, directory: str | Path, pattern: str = "*.csv") -> BatchReport:
        files = sorted(Path(directory).glob(pattern))
        return self.check_batch(files)
