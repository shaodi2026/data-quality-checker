"""Quality trend comparison between two check results.

``compare_reports`` takes two :class:`~.report.Report` objects (or two
report dicts as produced by ``Report.to_dict`` / stored JSON) and
produces a :class:`TrendReport`: score movement, per-dimension and
per-rule issue deltas, and the fields that worsened or improved most.
The trend renders as a Markdown document suitable for pasting into a
pull request, an issue, or a client-facing audit note.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from .report import Report


@dataclass(frozen=True)
class DimensionDelta:
    dimension: str
    score_before: float
    score_after: float
    score_delta: float
    issues_before: int
    issues_after: int
    issues_delta: int
    checks_before: int
    checks_after: int


@dataclass(frozen=True)
class RuleDelta:
    rule_id: str
    dimension: str
    issues_before: int
    issues_after: int
    delta: int


@dataclass(frozen=True)
class FieldDelta:
    field: str
    issues_before: int
    issues_after: int
    delta: int


@dataclass
class _Summary:
    source: str
    row_count: int
    score: float
    grade: str
    total_issues: int
    dimensions: dict[str, tuple[int, int, float]]  # dim -> (checks, issues, score)
    rule_counts: Counter
    rule_dimensions: dict[str, str]
    field_counts: Counter


def _summarize_report(report: Report) -> _Summary:
    rule_dimensions: dict[str, str] = {}
    for issue in report.issues:
        rule_dimensions.setdefault(issue.rule_id, issue.dimension)
    return _Summary(
        source=report.source,
        row_count=report.row_count,
        score=report.score,
        grade=report.grade,
        total_issues=len(report.issues),
        dimensions={
            dim: (stat.checks, stat.issues, stat.score)
            for dim, stat in report.stats.items()
        },
        rule_counts=Counter(issue.rule_id for issue in report.issues),
        rule_dimensions=rule_dimensions,
        field_counts=Counter(issue.field for issue in report.issues),
    )


def _summarize_dict(payload: dict) -> _Summary:
    for key in ("source", "row_count", "score", "grade", "issues"):
        if key not in payload:
            raise ValueError(f"report dict is missing key {key!r}")
    issues = payload["issues"]
    if not isinstance(issues, list):
        raise ValueError("report dict 'issues' must be a list")
    rule_counts: Counter = Counter()
    field_counts: Counter = Counter()
    rule_dimensions: dict[str, str] = {}
    dimension_issues: Counter = Counter()
    for entry in issues:
        if not isinstance(entry, dict):
            raise ValueError("each issue in a report dict must be an object")
        try:
            rule_id = str(entry["rule_id"])
            field_name = str(entry["field"])
            dimension = str(entry["dimension"])
        except KeyError as error:
            raise ValueError(f"issue entry is missing key {error}") from error
        rule_counts[rule_id] += 1
        field_counts[field_name] += 1
        dimension_issues[dimension] += 1
        rule_dimensions.setdefault(rule_id, dimension)
    dimensions: dict[str, tuple[int, int, float]] = {}
    stats = payload.get("dimension_stats")
    if isinstance(stats, dict):
        for dim, entry in stats.items():
            if isinstance(entry, dict):
                dimensions[str(dim)] = (
                    int(entry.get("checks", 0)),
                    int(entry.get("issues", dimension_issues.get(dim, 0))),
                    float(entry.get("score", 100.0)),
                )
    if not dimensions:
        scores = payload.get("dimension_scores", {})
        if isinstance(scores, dict):
            for dim, score in scores.items():
                dimensions[str(dim)] = (
                    0,
                    int(dimension_issues.get(dim, 0)),
                    float(score),
                )
    return _Summary(
        source=str(payload["source"]),
        row_count=int(payload["row_count"]),
        score=float(payload["score"]),
        grade=str(payload["grade"]),
        total_issues=len(issues),
        dimensions=dimensions,
        rule_counts=rule_counts,
        rule_dimensions=rule_dimensions,
        field_counts=field_counts,
    )


@dataclass
class TrendReport:
    """The difference between two quality reports (before -> after)."""

    before_source: str
    after_source: str
    score_before: float
    score_after: float
    grade_before: str
    grade_after: str
    row_count_before: int
    row_count_after: int
    total_issues_before: int
    total_issues_after: int
    dimension_deltas: list[DimensionDelta] = field(default_factory=list)
    rule_deltas: list[RuleDelta] = field(default_factory=list)
    field_deltas: list[FieldDelta] = field(default_factory=list)
    top_worsened_fields: list[FieldDelta] = field(default_factory=list)
    top_improved_fields: list[FieldDelta] = field(default_factory=list)

    @property
    def score_delta(self) -> float:
        return round(self.score_after - self.score_before, 2)

    @property
    def total_issues_delta(self) -> int:
        return self.total_issues_after - self.total_issues_before

    @property
    def worsened_rules(self) -> list[RuleDelta]:
        return [delta for delta in self.rule_deltas if delta.delta > 0]

    @property
    def improved_rules(self) -> list[RuleDelta]:
        return [delta for delta in self.rule_deltas if delta.delta < 0]

    def to_dict(self) -> dict[str, object]:
        return {
            "before_source": self.before_source,
            "after_source": self.after_source,
            "score_before": self.score_before,
            "score_after": self.score_after,
            "score_delta": self.score_delta,
            "grade_before": self.grade_before,
            "grade_after": self.grade_after,
            "row_count_before": self.row_count_before,
            "row_count_after": self.row_count_after,
            "total_issues_before": self.total_issues_before,
            "total_issues_after": self.total_issues_after,
            "total_issues_delta": self.total_issues_delta,
            "dimension_deltas": [
                {
                    "dimension": d.dimension,
                    "score_before": d.score_before,
                    "score_after": d.score_after,
                    "score_delta": d.score_delta,
                    "issues_before": d.issues_before,
                    "issues_after": d.issues_after,
                    "issues_delta": d.issues_delta,
                    "checks_before": d.checks_before,
                    "checks_after": d.checks_after,
                }
                for d in self.dimension_deltas
            ],
            "rule_deltas": [
                {
                    "rule_id": d.rule_id,
                    "dimension": d.dimension,
                    "issues_before": d.issues_before,
                    "issues_after": d.issues_after,
                    "delta": d.delta,
                }
                for d in self.rule_deltas
            ],
            "top_worsened_fields": [
                {
                    "field": d.field,
                    "issues_before": d.issues_before,
                    "issues_after": d.issues_after,
                    "delta": d.delta,
                }
                for d in self.top_worsened_fields
            ],
            "top_improved_fields": [
                {
                    "field": d.field,
                    "issues_before": d.issues_before,
                    "issues_after": d.issues_after,
                    "delta": d.delta,
                }
                for d in self.top_improved_fields
            ],
        }

    def to_markdown(self) -> str:
        lines: list[str] = []
        lines.append(
            f"# Data quality trend: {self.before_source} -> {self.after_source}"
        )
        lines.append("")
        lines.append(
            f"Score: {self.score_before:.2f} (grade {self.grade_before}) -> "
            f"{self.score_after:.2f} (grade {self.grade_after}) "
            f"({self.score_delta:+.2f})"
        )
        lines.append(
            f"Rows: {self.row_count_before} -> {self.row_count_after} | "
            f"Issues: {self.total_issues_before} -> {self.total_issues_after} "
            f"({self.total_issues_delta:+d})"
        )
        lines.append("")
        lines.append("## Dimension scores")
        lines.append("")
        if self.dimension_deltas:
            lines.append(
                "| Dimension | Score before | Score after | Delta | "
                "Issues before | Issues after |"
            )
            lines.append("|---|---|---|---|---|---|")
            for delta in self.dimension_deltas:
                lines.append(
                    f"| {delta.dimension} | {delta.score_before:.2f} | "
                    f"{delta.score_after:.2f} | {delta.score_delta:+.2f} | "
                    f"{delta.issues_before} | {delta.issues_after} |"
                )
        else:
            lines.append("No dimension statistics in either report.")
        lines.append("")
        lines.append("## Rule issue changes")
        lines.append("")
        changed_rules = [d for d in self.rule_deltas if d.delta != 0]
        if changed_rules:
            lines.append("| Rule | Dimension | Before | After | Delta |")
            lines.append("|---|---|---|---|---|")
            for delta in changed_rules:
                lines.append(
                    f"| {delta.rule_id} | {delta.dimension} | "
                    f"{delta.issues_before} | {delta.issues_after} | "
                    f"{delta.delta:+d} |"
                )
        else:
            lines.append("No rule changed its issue count.")
        lines.append("")
        lines.append("## Top worsened fields")
        lines.append("")
        if self.top_worsened_fields:
            lines.append("| Field | Before | After | Delta |")
            lines.append("|---|---|---|---|")
            for delta in self.top_worsened_fields:
                lines.append(
                    f"| {delta.field} | {delta.issues_before} | "
                    f"{delta.issues_after} | {delta.delta:+d} |"
                )
        else:
            lines.append("No field got worse.")
        lines.append("")
        lines.append("## Top improved fields")
        lines.append("")
        if self.top_improved_fields:
            lines.append("| Field | Before | After | Delta |")
            lines.append("|---|---|---|---|")
            for delta in self.top_improved_fields:
                lines.append(
                    f"| {delta.field} | {delta.issues_before} | "
                    f"{delta.issues_after} | {delta.delta:+d} |"
                )
        else:
            lines.append("No field improved.")
        return "\n".join(lines) + "\n"


def _build_trend(before: _Summary, after: _Summary, top_n: int) -> TrendReport:
    if top_n < 0:
        raise ValueError("top_n must be non-negative")
    dimension_deltas: list[DimensionDelta] = []
    for dimension in sorted(set(before.dimensions) | set(after.dimensions)):
        checks_b, issues_b, score_b = before.dimensions.get(dimension, (0, 0, 100.0))
        checks_a, issues_a, score_a = after.dimensions.get(dimension, (0, 0, 100.0))
        dimension_deltas.append(
            DimensionDelta(
                dimension=dimension,
                score_before=score_b,
                score_after=score_a,
                score_delta=round(score_a - score_b, 2),
                issues_before=issues_b,
                issues_after=issues_a,
                issues_delta=issues_a - issues_b,
                checks_before=checks_b,
                checks_after=checks_a,
            )
        )

    rule_deltas: list[RuleDelta] = []
    for rule_id in set(before.rule_counts) | set(after.rule_counts):
        count_b = before.rule_counts.get(rule_id, 0)
        count_a = after.rule_counts.get(rule_id, 0)
        dimension = after.rule_dimensions.get(
            rule_id, before.rule_dimensions.get(rule_id, "")
        )
        rule_deltas.append(
            RuleDelta(rule_id, dimension, count_b, count_a, count_a - count_b)
        )
    rule_deltas.sort(key=lambda d: (-d.delta, d.rule_id))

    field_deltas: list[FieldDelta] = []
    for field_name in set(before.field_counts) | set(after.field_counts):
        count_b = before.field_counts.get(field_name, 0)
        count_a = after.field_counts.get(field_name, 0)
        field_deltas.append(
            FieldDelta(field_name, count_b, count_a, count_a - count_b)
        )
    field_deltas.sort(key=lambda d: (-d.delta, d.field))

    worsened = sorted(
        (d for d in field_deltas if d.delta > 0), key=lambda d: (-d.delta, d.field)
    )[:top_n]
    improved = sorted(
        (d for d in field_deltas if d.delta < 0), key=lambda d: (d.delta, d.field)
    )[:top_n]

    return TrendReport(
        before_source=before.source,
        after_source=after.source,
        score_before=before.score,
        score_after=after.score,
        grade_before=before.grade,
        grade_after=after.grade,
        row_count_before=before.row_count,
        row_count_after=after.row_count,
        total_issues_before=before.total_issues,
        total_issues_after=after.total_issues,
        dimension_deltas=dimension_deltas,
        rule_deltas=rule_deltas,
        field_deltas=field_deltas,
        top_worsened_fields=worsened,
        top_improved_fields=improved,
    )


def compare_reports(before: Report, after: Report, top_n: int = 5) -> TrendReport:
    """Compare two reports; ``after`` is the newer run."""
    return _build_trend(_summarize_report(before), _summarize_report(after), top_n)


def compare_dicts(before: dict, after: dict, top_n: int = 5) -> TrendReport:
    """Compare two report dicts (``Report.to_dict`` output or stored JSON)."""
    return _build_trend(_summarize_dict(before), _summarize_dict(after), top_n)
