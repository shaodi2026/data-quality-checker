"""Incremental validation driven by per-row fingerprints.

A *snapshot* (:class:`PreviousRun`) captures, for one full check, the
SHA-256 fingerprint of every row, the issues found, and each rule's
per-row check contribution. A later incremental check compares the new
rows against those fingerprints position by position:

- unchanged rows (same position, same fingerprint) reuse their previous
  issues and check counts verbatim -- row-local rules are not re-run;
- new or changed rows are evaluated normally;
- ``UniqueRule`` is the one global rule: a changed row can make an
  unchanged row a duplicate (or stop being one), so uniqueness is always
  recomputed over all rows. That pass is a single hash-table scan.

The merged result is exactly what a full check of the new rows would
produce (the test suite proves this against brute-force full checks on
random mutated datasets), while the report additionally classifies
issues as new, fixed, or unchanged.

Snapshots serialize to JSON so a pipeline can store one fingerprint file
per dataset and diff every new delivery against it.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from operator import itemgetter
from pathlib import Path
from typing import Sequence

from .report import Report, _jsonable
from .rules import Issue, Row, Rule, UniqueRule
from .scorer import DimensionStat

SNAPSHOT_FORMAT = "dqc-fingerprints"
SNAPSHOT_VERSION = 1


# Per key-set cache: canonical key order, its encoded prefix, and a
# C-implemented itemgetter extracting values in that order. A
# single-entry memo (keyed by an immutable keys tuple) covers the
# common case of consecutive rows sharing one key order.
_FINGERPRINT_CACHE: dict[tuple, tuple[bytes, object]] = {}
_LAST_PLAN: list = [None, None]  # [keys tuple, plan]


def _fingerprint_plan(row: Row) -> tuple[bytes, object]:
    cache_key = tuple(row.keys())
    if cache_key == _LAST_PLAN[0]:
        return _LAST_PLAN[1]
    cached = _FINGERPRINT_CACHE.get(cache_key)
    if cached is None:
        if len(_FINGERPRINT_CACHE) > 1024:
            _FINGERPRINT_CACHE.clear()
        ordered = tuple(
            sorted(cache_key, key=lambda key: (str(key), type(key).__name__))
        )
        prefix = repr(ordered).encode("utf-8")
        getter = itemgetter(*ordered) if len(ordered) > 1 else None
        cached = (prefix, getter)
        _FINGERPRINT_CACHE[cache_key] = cached
    _LAST_PLAN[0] = cache_key
    _LAST_PLAN[1] = cached
    return cached


def _fingerprint_digest(row: Row) -> bytes:
    prefix, getter = _fingerprint_plan(row)
    if getter is not None:
        values = getter(row)
    elif row:
        values = (next(iter(row.values())),)
    else:
        values = ()
    # repr() of the value tuple is type-sensitive ("1" != 1 != 1.0)
    # and unambiguous; the key-order prefix separates different key sets.
    return hashlib.sha256(prefix + repr(values).encode("utf-8")).digest()


def fingerprint_row(row: Row) -> str:
    """Stable SHA-256 fingerprint of one row, as a hex string.

    Key order does not matter; value types do (``"1"`` and ``1`` hash
    differently), so a type change counts as a row change. Fingerprints
    are stable across runs for str/int/float/bool/None values (the
    tabular-data types); other value types are encoded via ``repr``.
    """
    return _fingerprint_digest(row).hex()


@dataclass
class PreviousRun:
    """Snapshot of a completed full check, used as the incremental base."""

    fingerprints: list[bytes]
    issues: list[Issue]
    row_checks: list[dict[str, int]]
    rule_ids: list[str]
    source: str = "<memory>"
    rule_check_totals: dict[str, int] = field(default_factory=dict)

    @property
    def row_count(self) -> int:
        return len(self.fingerprints)

    def to_dict(self) -> dict[str, object]:
        return {
            "format": SNAPSHOT_FORMAT,
            "version": SNAPSHOT_VERSION,
            "source": self.source,
            "rule_ids": list(self.rule_ids),
            "rule_check_totals": dict(self.rule_check_totals),
            "fingerprints": [digest.hex() for digest in self.fingerprints],
            "row_checks": [dict(counts) for counts in self.row_checks],
            "issues": [
                {
                    "row_number": issue.row_number,
                    "field": issue.field,
                    "rule_id": issue.rule_id,
                    "dimension": issue.dimension,
                    "actual_value": _jsonable(issue.actual_value),
                    "message": issue.message,
                }
                for issue in self.issues
            ],
        }

    @classmethod
    def from_dict(cls, payload: object) -> "PreviousRun":
        if not isinstance(payload, dict):
            raise ValueError("fingerprint payload must be a JSON object")
        if payload.get("format") != SNAPSHOT_FORMAT:
            raise ValueError(
                f"unrecognized fingerprint format: {payload.get('format')!r}"
            )
        if payload.get("version") != SNAPSHOT_VERSION:
            raise ValueError(
                f"unsupported fingerprint version: {payload.get('version')!r}"
            )
        fingerprints = payload.get("fingerprints")
        row_checks = payload.get("row_checks")
        rule_ids = payload.get("rule_ids")
        raw_issues = payload.get("issues")
        if not isinstance(fingerprints, list) or not all(
            isinstance(item, str) for item in fingerprints
        ):
            raise ValueError("'fingerprints' must be a list of hex strings")
        try:
            digests = [bytes.fromhex(item) for item in fingerprints]
        except ValueError as error:
            raise ValueError(f"'fingerprints' contains a non-hex entry: {error}") from error
        if any(len(digest) != 32 for digest in digests):
            raise ValueError("'fingerprints' entries must be SHA-256 digests (32 bytes)")
        if not isinstance(row_checks, list) or len(row_checks) != len(fingerprints):
            raise ValueError("'row_checks' must have one entry per fingerprint")
        if not isinstance(rule_ids, list) or not all(
            isinstance(item, str) for item in rule_ids
        ):
            raise ValueError("'rule_ids' must be a list of strings")
        if not isinstance(raw_issues, list):
            raise ValueError("'issues' must be a list")
        issues: list[Issue] = []
        for entry in raw_issues:
            if not isinstance(entry, dict):
                raise ValueError("each stored issue must be an object")
            try:
                issues.append(
                    Issue(
                        row_number=int(entry["row_number"]),
                        field=str(entry["field"]),
                        rule_id=str(entry["rule_id"]),
                        dimension=str(entry["dimension"]),
                        actual_value=entry.get("actual_value"),
                        message=str(entry["message"]),
                    )
                )
            except (KeyError, TypeError, ValueError) as error:
                raise ValueError(f"malformed stored issue: {entry!r}") from error
        parsed_checks: list[dict[str, int]] = []
        for entry in row_checks:
            if not isinstance(entry, dict):
                raise ValueError("each 'row_checks' entry must be an object")
            parsed_checks.append({str(k): int(v) for k, v in entry.items()})
        totals_payload = payload.get("rule_check_totals")
        if isinstance(totals_payload, dict):
            totals = {str(k): int(v) for k, v in totals_payload.items()}
        else:
            totals = {}
            for counts in parsed_checks:
                for rule_id, count in counts.items():
                    totals[rule_id] = totals.get(rule_id, 0) + count
        return cls(
            fingerprints=digests,
            issues=issues,
            row_checks=parsed_checks,
            rule_ids=list(rule_ids),
            source=str(payload.get("source", "<memory>")),
            rule_check_totals=totals,
        )

    def save(self, path: str | Path) -> None:
        Path(path).write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    @classmethod
    def load(cls, path: str | Path) -> "PreviousRun":
        try:
            payload = json.loads(Path(path).read_text(encoding="utf-8"))
        except json.JSONDecodeError as error:
            raise ValueError(f"fingerprint file is not valid JSON: {error}") from error
        return cls.from_dict(payload)


def _bulk_row_checks(rules: Sequence[Rule], rows: Sequence[Row]) -> list[dict[str, int]]:
    columns = [(rule.rule_id, rule.checks_column(rows)) for rule in rules]
    return [
        {rule_id: column[index] for rule_id, column in columns if column[index]}
        for index in range(len(rows))
    ]


def make_snapshot(checker, rows: Sequence[Row], source: str = "<memory>") -> PreviousRun:
    """Run a full check and capture everything an incremental run needs."""
    materialized = [dict(row) for row in rows]
    report = checker.check(materialized, source=source)
    row_checks = _bulk_row_checks(checker.rules, materialized)
    totals: dict[str, int] = {}
    for counts in row_checks:
        for rule_id, count in counts.items():
            totals[rule_id] = totals.get(rule_id, 0) + count
    return PreviousRun(
        fingerprints=[_fingerprint_digest(row) for row in materialized],
        issues=list(report.issues),
        row_checks=row_checks,
        rule_ids=[rule.rule_id for rule in checker.rules],
        source=source,
        rule_check_totals=totals,
    )


@dataclass
class IncrementalReport:
    """Result of an incremental check.

    ``report`` is the merged, full-equivalent report for the new rows.
    ``new_issues`` / ``fixed_issues`` classify the change against the
    previous run by issue key (row number, field, rule id).
    """

    report: Report
    new_issues: list[Issue] = field(default_factory=list)
    fixed_issues: list[Issue] = field(default_factory=list)
    unchanged_issue_count: int = 0
    unchanged_rows: int = 0
    changed_rows: int = 0
    new_rows: int = 0
    removed_rows: int = 0
    rows_rechecked: int = 0
    unique_rows_scanned: int = 0
    previous_source: str = "<memory>"
    fingerprints: list[bytes] = field(default_factory=list)
    row_checks: list[dict[str, int]] = field(default_factory=list)
    rule_ids: list[str] = field(default_factory=list)

    @property
    def score(self) -> float:
        return self.report.score

    def next_snapshot(self) -> PreviousRun:
        """Snapshot of the current rows, ready to base the next run on."""
        totals: dict[str, int] = {}
        for counts in self.row_checks:
            for rule_id, count in counts.items():
                totals[rule_id] = totals.get(rule_id, 0) + count
        return PreviousRun(
            fingerprints=list(self.fingerprints),
            issues=list(self.report.issues),
            row_checks=[dict(counts) for counts in self.row_checks],
            rule_ids=list(self.rule_ids),
            source=self.report.source,
            rule_check_totals=totals,
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "source": self.report.source,
            "previous_source": self.previous_source,
            "score": self.report.score,
            "grade": self.report.grade,
            "rows": {
                "unchanged": self.unchanged_rows,
                "changed": self.changed_rows,
                "new": self.new_rows,
                "removed": self.removed_rows,
                "rechecked": self.rows_rechecked,
                "unique_scanned": self.unique_rows_scanned,
            },
            "issues": {
                "new": len(self.new_issues),
                "fixed": len(self.fixed_issues),
                "unchanged": self.unchanged_issue_count,
                "total": len(self.report.issues),
            },
            "report": self.report.to_dict(),
        }

    def to_text(self) -> str:
        lines = [
            f"Incremental check: {self.report.source} "
            f"(base: {self.previous_source})",
            f"Rows: {self.unchanged_rows} unchanged, {self.changed_rows} changed, "
            f"{self.new_rows} new, {self.removed_rows} removed",
            f"Rows rechecked: {self.rows_rechecked} "
            f"(uniqueness scanned {self.unique_rows_scanned} rows)",
            f"Issues: {len(self.new_issues)} new, {len(self.fixed_issues)} fixed, "
            f"{self.unchanged_issue_count} unchanged",
            f"Quality score: {self.report.score:.2f} (grade {self.report.grade})",
        ]
        if self.new_issues:
            lines.append("New issues:")
            for issue in self.new_issues:
                lines.append(
                    f"  row {issue.row_number} | {issue.field} | {issue.rule_id} "
                    f"| actual={issue.actual_value!r} | {issue.message}"
                )
        if self.fixed_issues:
            lines.append("Fixed issues:")
            for issue in self.fixed_issues:
                lines.append(
                    f"  row {issue.row_number} | {issue.field} | {issue.rule_id} "
                    f"| was actual={issue.actual_value!r} | {issue.message}"
                )
        return "\n".join(lines)


def incremental_check(
    checker,
    rows: Sequence[Row],
    previous: PreviousRun,
    source: str = "<memory>",
) -> IncrementalReport:
    """Validate ``rows`` against a previous snapshot.

    Row identity is positional: row *i* of the new data is compared with
    row *i* of the snapshot. Inserting a row in the middle therefore
    marks every following row as changed (their fingerprints no longer
    line up), which is conservative and always correct.
    """
    rule_ids = [rule.rule_id for rule in checker.rules]
    if rule_ids != list(previous.rule_ids):
        raise ValueError(
            "rule set changed since the snapshot was taken "
            f"(snapshot: {list(previous.rule_ids)}, current: {rule_ids}); "
            "run a full check and take a new snapshot"
        )
    materialized = [dict(row) for row in rows]
    fingerprints = [_fingerprint_digest(row) for row in materialized]
    previous_count = previous.row_count
    current_count = len(materialized)

    unchanged: set[int] = set()
    changed: list[int] = []
    for index in range(min(previous_count, current_count)):
        if fingerprints[index] == previous.fingerprints[index]:
            unchanged.add(index)
        else:
            changed.append(index)
    new_indices = list(range(previous_count, current_count))
    recheck_indices = sorted(changed + new_indices)
    # Previous rows whose check contributions are not reused: changed
    # rows plus rows removed by shrinkage.
    excluded_indices = changed + list(range(current_count, previous_count))

    previous_issues_by_rule: dict[str, list[Issue]] = {}
    for issue in previous.issues:
        previous_issues_by_rule.setdefault(issue.rule_id, []).append(issue)

    previous_totals = previous.rule_check_totals
    if not previous_totals and previous.row_checks:
        previous_totals = {}
        for counts in previous.row_checks:
            for rule_id, count in counts.items():
                previous_totals[rule_id] = previous_totals.get(rule_id, 0) + count

    merged_issues: list[Issue] = []
    dimension_checks: dict[str, int] = {}
    dimension_issues: dict[str, int] = {}
    # Unchanged rows reuse their previous check-count dicts directly:
    # only rechecked rows (fresh dicts) are ever written to below.
    merged_row_checks: list[dict[str, int]] = [
        previous.row_checks[index] if index in unchanged else {}
        for index in range(current_count)
    ]
    unique_rows_scanned = 0

    for rule in checker.rules:
        if isinstance(rule, UniqueRule):
            result = rule.evaluate(materialized)
            unique_rows_scanned = current_count
            rule_issues = list(result.issues)
            total_checks = result.checks
            for index in recheck_indices:
                checks = rule.row_checks(materialized[index])
                if checks:
                    merged_row_checks[index][rule.rule_id] = checks
        else:
            sublist = [materialized[index] for index in recheck_indices]
            result = rule.evaluate(sublist)
            rule_issues = [
                Issue(
                    row_number=recheck_indices[issue.row_number - 1] + 1,
                    field=issue.field,
                    rule_id=issue.rule_id,
                    dimension=issue.dimension,
                    actual_value=issue.actual_value,
                    message=issue.message,
                )
                for issue in result.issues
            ]
            reused = [
                issue
                for issue in previous_issues_by_rule.get(rule.rule_id, [])
                if (issue.row_number - 1) in unchanged
            ]
            rule_issues.extend(reused)
            # Reused checks = previous total minus the contributions of
            # rows that changed or were removed (usually far fewer rows
            # than the unchanged set).
            excluded_checks = sum(
                previous.row_checks[index].get(rule.rule_id, 0)
                for index in excluded_indices
            )
            reused_checks = previous_totals.get(rule.rule_id, 0) - excluded_checks
            total_checks = result.checks + reused_checks
            for index in recheck_indices:
                checks = rule.row_checks(materialized[index])
                if checks:
                    merged_row_checks[index][rule.rule_id] = checks
        merged_issues.extend(rule_issues)
        dimension_checks[rule.dimension] = (
            dimension_checks.get(rule.dimension, 0) + total_checks
        )
        dimension_issues[rule.dimension] = (
            dimension_issues.get(rule.dimension, 0) + len(rule_issues)
        )

    merged_issues.sort(key=lambda i: (i.row_number, i.field, i.rule_id))
    stats = {
        dimension: DimensionStat(dimension, total, dimension_issues.get(dimension, 0))
        for dimension, total in dimension_checks.items()
    }
    report = Report(
        source=source,
        row_count=current_count,
        issues=merged_issues,
        stats=stats,
        weights=checker.weights,
    )

    current_keys = {issue.key() for issue in merged_issues}
    previous_keys = {issue.key() for issue in previous.issues}
    new_issues = [issue for issue in merged_issues if issue.key() not in previous_keys]
    fixed_issues = [
        issue for issue in previous.issues if issue.key() not in current_keys
    ]

    return IncrementalReport(
        report=report,
        new_issues=new_issues,
        fixed_issues=fixed_issues,
        unchanged_issue_count=len(current_keys & previous_keys),
        unchanged_rows=len(unchanged),
        changed_rows=len(changed),
        new_rows=len(new_indices),
        removed_rows=max(0, previous_count - current_count),
        rows_rechecked=len(recheck_indices),
        unique_rows_scanned=unique_rows_scanned,
        previous_source=previous.source,
        fingerprints=fingerprints,
        row_checks=merged_row_checks,
        rule_ids=rule_ids,
    )
