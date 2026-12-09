"""Quality report: located issues, scores, and text/JSON rendering."""
from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field

from .rules import Issue
from .scorer import DimensionStat, grade_for, overall_score


@dataclass
class Report:
    source: str
    row_count: int
    issues: list[Issue] = field(default_factory=list)
    stats: dict[str, DimensionStat] = field(default_factory=dict)
    weights: dict[str, float] | None = None

    @property
    def score(self) -> float:
        return overall_score(self.stats, self.weights)

    @property
    def grade(self) -> str:
        return grade_for(self.score)

    @property
    def dimension_scores(self) -> dict[str, float]:
        return {d: s.score for d, s in sorted(self.stats.items())}

    def issues_by_dimension(self) -> dict[str, int]:
        return dict(Counter(i.dimension for i in self.issues))

    def issues_by_rule(self) -> dict[str, int]:
        return dict(Counter(i.rule_id for i in self.issues))

    def to_dict(self) -> dict[str, object]:
        return {
            "source": self.source,
            "row_count": self.row_count,
            "score": self.score,
            "grade": self.grade,
            "dimension_scores": self.dimension_scores,
            "dimension_stats": {
                dim: {"checks": stat.checks, "issues": stat.issues, "score": stat.score}
                for dim, stat in sorted(self.stats.items())
            },
            "issues_by_dimension": self.issues_by_dimension(),
            "issues": [
                {
                    "row_number": i.row_number,
                    "field": i.field,
                    "rule_id": i.rule_id,
                    "dimension": i.dimension,
                    "actual_value": _jsonable(i.actual_value),
                    "message": i.message,
                }
                for i in self.issues
            ],
        }

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    def to_text(self) -> str:
        lines: list[str] = []
        lines.append(f"Source: {self.source}")
        lines.append(f"Rows: {self.row_count}")
        lines.append(f"Quality score: {self.score:.2f} (grade {self.grade})")
        lines.append("Dimension scores:")
        for dim, stat in sorted(self.stats.items()):
            lines.append(
                f"  {dim}: {stat.score:.2f} "
                f"({stat.issues} issues / {stat.checks} checks)"
            )
        lines.append(f"Issues: {len(self.issues)}")
        for issue in self.issues:
            lines.append(
                f"  row {issue.row_number} | {issue.field} | {issue.rule_id} "
                f"| {issue.dimension} | actual={issue.actual_value!r} | {issue.message}"
            )
        return "\n".join(lines)


@dataclass
class BatchReport:
    reports: list[Report] = field(default_factory=list)

    @property
    def total_rows(self) -> int:
        return sum(r.row_count for r in self.reports)

    @property
    def total_issues(self) -> int:
        return sum(len(r.issues) for r in self.reports)

    @property
    def average_score(self) -> float:
        if not self.reports:
            return 100.0
        weighted = sum(r.score * r.row_count for r in self.reports)
        if self.total_rows == 0:
            return round(sum(r.score for r in self.reports) / len(self.reports), 2)
        return round(weighted / self.total_rows, 2)

    @property
    def grade(self) -> str:
        return grade_for(self.average_score)

    def to_dict(self) -> dict[str, object]:
        return {
            "files": len(self.reports),
            "total_rows": self.total_rows,
            "total_issues": self.total_issues,
            "average_score": self.average_score,
            "grade": self.grade,
            "reports": [r.to_dict() for r in self.reports],
        }

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    def to_text(self) -> str:
        lines: list[str] = []
        lines.append(
            f"Batch: {len(self.reports)} files, {self.total_rows} rows, "
            f"{self.total_issues} issues"
        )
        lines.append(f"Average quality score: {self.average_score:.2f} (grade {self.grade})")
        for report in self.reports:
            lines.append(
                f"  {report.source}: score {report.score:.2f} "
                f"(grade {report.grade}), {len(report.issues)} issues / {report.row_count} rows"
            )
        return "\n".join(lines)


def _jsonable(value: object) -> object:
    if isinstance(value, tuple):
        return [_jsonable(v) for v in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)
