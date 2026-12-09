"""Rule definitions for the four data-quality dimensions.

Dimensions:
- completeness: values are present (non-null / non-empty)
- uniqueness: keys do not repeat
- consistency: formats agree and cross-field relations hold
- validity: values lie in allowed ranges, enums, or patterns
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, Iterable, Sequence

Row = dict[str, object]

DIMENSIONS = ("completeness", "uniqueness", "consistency", "validity")


def is_missing(value: object) -> bool:
    """A value is missing when it is None or a blank string."""
    if value is None or value == "":
        return True
    return type(value) is str and value.strip() == ""


@dataclass(frozen=True)
class Issue:
    """One located quality problem."""

    row_number: int  # 1-based data row number (first data row is 1)
    field: str
    rule_id: str
    dimension: str
    actual_value: object
    message: str

    def key(self) -> tuple[int, str, str]:
        return (self.row_number, self.field, self.rule_id)


@dataclass
class RuleResult:
    issues: list[Issue]
    checks: int  # number of evaluations performed


class Rule:
    """Base class. Subclasses evaluate rows and return issues + check count."""

    dimension: str = "validity"

    def __init__(self, rule_id: str) -> None:
        self.rule_id = rule_id

    def evaluate(self, rows: Sequence[Row]) -> RuleResult:  # pragma: no cover
        raise RuntimeError("Rule subclasses must implement evaluate()")

    def row_checks(self, row: Row) -> int:
        """Checks this rule performs on a single row (0 or 1 here).

        Used by incremental validation to account for check counts
        without re-evaluating unchanged rows. The default falls back to
        a one-row evaluation; built-in rules override with O(1) tests.
        """
        return self.evaluate([row]).checks

    def checks_column(self, rows: Sequence[Row]) -> list[int]:
        """Per-row check counts for many rows (bulk form of row_checks)."""
        return [self.row_checks(row) for row in rows]


class NotNullRule(Rule):
    """Completeness: field must be present and non-blank on every row."""

    dimension = "completeness"

    def __init__(self, field: str, rule_id: str | None = None) -> None:
        super().__init__(rule_id or f"not_null:{field}")
        self.field = field

    def row_checks(self, row: Row) -> int:
        return 1

    def checks_column(self, rows: Sequence[Row]) -> list[int]:
        return [1] * len(rows)

    def evaluate(self, rows: Sequence[Row]) -> RuleResult:
        issues: list[Issue] = []
        for index, row in enumerate(rows, start=1):
            value = row.get(self.field)
            if is_missing(value):
                issues.append(
                    Issue(index, self.field, self.rule_id, self.dimension, value,
                          f"{self.field} is missing")
                )
        return RuleResult(issues, len(rows))


class UniqueRule(Rule):
    """Uniqueness: the key (one field or a composite) must not repeat.

    Every occurrence after the first is reported. Rows whose key is fully
    missing are skipped (completeness rules cover them).
    """

    dimension = "uniqueness"

    def __init__(self, fields: str | Sequence[str], rule_id: str | None = None) -> None:
        self.fields = (fields,) if isinstance(fields, str) else tuple(fields)
        super().__init__(rule_id or f"unique:{'+'.join(self.fields)}")

    def row_checks(self, row: Row) -> int:
        return 0 if all(is_missing(row.get(f)) for f in self.fields) else 1

    def checks_column(self, rows: Sequence[Row]) -> list[int]:
        fields = self.fields
        missing = is_missing
        return [
            0 if all(missing(row.get(f)) for f in fields) else 1 for row in rows
        ]

    def evaluate(self, rows: Sequence[Row]) -> RuleResult:
        issues: list[Issue] = []
        checks = 0
        label = "+".join(self.fields)
        fields = self.fields
        missing = is_missing
        if len(fields) == 1:
            field = fields[0]
            seen_single: dict[object, int] = {}
            for index, row in enumerate(rows, start=1):
                value = row.get(field)
                if missing(value):
                    continue
                checks += 1
                first_seen = seen_single.get(value)
                if first_seen is not None:
                    issues.append(
                        Issue(index, label, self.rule_id, self.dimension, value,
                              f"duplicate key {(value,)!r}, first seen at row {first_seen}")
                    )
                else:
                    seen_single[value] = index
            return RuleResult(issues, checks)
        seen: dict[tuple[object, ...], int] = {}
        if len(fields) == 2:
            first_field, second_field = fields
            for index, row in enumerate(rows, start=1):
                key = (row.get(first_field), row.get(second_field))
                if missing(key[0]) and missing(key[1]):
                    continue
                checks += 1
                first_seen = seen.get(key)
                if first_seen is not None:
                    issues.append(
                        Issue(index, label, self.rule_id, self.dimension, key,
                              f"duplicate key {key!r}, first seen at row {first_seen}")
                    )
                else:
                    seen[key] = index
            return RuleResult(issues, checks)
        for index, row in enumerate(rows, start=1):
            key = tuple(row.get(f) for f in fields)
            if all(missing(v) for v in key):
                continue
            checks += 1
            first_seen = seen.get(key)
            if first_seen is not None:
                issues.append(
                    Issue(index, label, self.rule_id, self.dimension, key,
                          f"duplicate key {key!r}, first seen at row {first_seen}")
                )
            else:
                seen[key] = index
        return RuleResult(issues, checks)


class RangeRule(Rule):
    """Validity: numeric field must parse and lie within [minimum, maximum]."""

    dimension = "validity"

    def __init__(
        self,
        field: str,
        minimum: float | None = None,
        maximum: float | None = None,
        rule_id: str | None = None,
    ) -> None:
        super().__init__(rule_id or f"range:{field}")
        self.field = field
        self.minimum = minimum
        self.maximum = maximum

    def row_checks(self, row: Row) -> int:
        return 0 if is_missing(row.get(self.field)) else 1

    def checks_column(self, rows: Sequence[Row]) -> list[int]:
        field = self.field
        missing = is_missing
        return [0 if missing(row.get(field)) else 1 for row in rows]

    def evaluate(self, rows: Sequence[Row]) -> RuleResult:
        issues: list[Issue] = []
        checks = 0
        for index, row in enumerate(rows, start=1):
            value = row.get(self.field)
            if is_missing(value):
                continue
            checks += 1
            try:
                number = float(str(value).strip())
            except ValueError:
                issues.append(
                    Issue(index, self.field, self.rule_id, self.dimension, value,
                          f"{self.field}={value!r} is not numeric")
                )
                continue
            if self.minimum is not None and number < self.minimum:
                issues.append(
                    Issue(index, self.field, self.rule_id, self.dimension, value,
                          f"{self.field}={number} is below minimum {self.minimum}")
                )
            elif self.maximum is not None and number > self.maximum:
                issues.append(
                    Issue(index, self.field, self.rule_id, self.dimension, value,
                          f"{self.field}={number} is above maximum {self.maximum}")
                )
        return RuleResult(issues, checks)


class EnumRule(Rule):
    """Validity: field value must belong to the allowed set."""

    dimension = "validity"

    def __init__(self, field: str, allowed: Iterable[object], rule_id: str | None = None) -> None:
        super().__init__(rule_id or f"enum:{field}")
        self.field = field
        self.allowed = tuple(allowed)
        self._allowed_set = set(self.allowed)

    def row_checks(self, row: Row) -> int:
        return 0 if is_missing(row.get(self.field)) else 1

    def checks_column(self, rows: Sequence[Row]) -> list[int]:
        field = self.field
        missing = is_missing
        return [0 if missing(row.get(field)) else 1 for row in rows]

    def evaluate(self, rows: Sequence[Row]) -> RuleResult:
        issues: list[Issue] = []
        checks = 0
        for index, row in enumerate(rows, start=1):
            value = row.get(self.field)
            if is_missing(value):
                continue
            checks += 1
            if value not in self._allowed_set:
                issues.append(
                    Issue(index, self.field, self.rule_id, self.dimension, value,
                          f"{self.field}={value!r} not in {sorted(map(str, self.allowed))}")
                )
        return RuleResult(issues, checks)


class RegexRule(Rule):
    """Validity: field value must fully match a regular expression."""

    dimension = "validity"

    def __init__(self, field: str, pattern: str, rule_id: str | None = None) -> None:
        super().__init__(rule_id or f"regex:{field}")
        self.field = field
        self.pattern = pattern
        self._compiled = re.compile(pattern)

    def row_checks(self, row: Row) -> int:
        return 0 if is_missing(row.get(self.field)) else 1

    def checks_column(self, rows: Sequence[Row]) -> list[int]:
        field = self.field
        missing = is_missing
        return [0 if missing(row.get(field)) else 1 for row in rows]

    def evaluate(self, rows: Sequence[Row]) -> RuleResult:
        issues: list[Issue] = []
        checks = 0
        for index, row in enumerate(rows, start=1):
            value = row.get(self.field)
            if is_missing(value):
                continue
            checks += 1
            if not self._compiled.fullmatch(str(value)):
                issues.append(
                    Issue(index, self.field, self.rule_id, self.dimension, value,
                          f"{self.field}={value!r} does not match {self.pattern}")
                )
        return RuleResult(issues, checks)


class FormatRule(Rule):
    """Consistency: every value must follow one canonical format.

    Unlike RegexRule (validity), FormatRule is about agreement across rows:
    values that are individually plausible but written differently
    (e.g. mixed date separators or case styles) are flagged here.
    The canonical form is defined by a normalizer: a value is consistent
    when normalizer(value) == value.
    """

    dimension = "consistency"

    def __init__(
        self,
        field: str,
        normalizer: Callable[[str], str],
        description: str = "canonical format",
        rule_id: str | None = None,
    ) -> None:
        super().__init__(rule_id or f"format:{field}")
        self.field = field
        self.normalizer = normalizer
        self.description = description

    def row_checks(self, row: Row) -> int:
        return 0 if is_missing(row.get(self.field)) else 1

    def checks_column(self, rows: Sequence[Row]) -> list[int]:
        field = self.field
        missing = is_missing
        return [0 if missing(row.get(field)) else 1 for row in rows]

    def evaluate(self, rows: Sequence[Row]) -> RuleResult:
        issues: list[Issue] = []
        checks = 0
        for index, row in enumerate(rows, start=1):
            value = row.get(self.field)
            if is_missing(value):
                continue
            checks += 1
            text = str(value)
            canonical = self.normalizer(text)
            if canonical != text:
                issues.append(
                    Issue(index, self.field, self.rule_id, self.dimension, value,
                          f"{self.field}={value!r} should be {canonical!r} ({self.description})")
                )
        return RuleResult(issues, checks)


class CrossFieldRule(Rule):
    """Consistency: a relation between fields of the same row must hold.

    predicate receives the row and returns True when consistent.
    Rows where predicate raises KeyError/ValueError/TypeError are skipped
    only when a required field is missing; other errors propagate.
    """

    dimension = "consistency"

    def __init__(
        self,
        rule_id: str,
        fields: Sequence[str],
        predicate: Callable[[Row], bool],
        message: str,
    ) -> None:
        super().__init__(rule_id)
        self.fields = tuple(fields)
        self.predicate = predicate
        self.message = message

    def row_checks(self, row: Row) -> int:
        return 0 if any(is_missing(row.get(f)) for f in self.fields) else 1

    def checks_column(self, rows: Sequence[Row]) -> list[int]:
        fields = self.fields
        missing = is_missing
        return [
            0 if any(missing(row.get(f)) for f in fields) else 1 for row in rows
        ]

    def evaluate(self, rows: Sequence[Row]) -> RuleResult:
        issues: list[Issue] = []
        checks = 0
        label = "+".join(self.fields)
        for index, row in enumerate(rows, start=1):
            if any(is_missing(row.get(f)) for f in self.fields):
                continue
            checks += 1
            if not self.predicate(row):
                actual = tuple(row.get(f) for f in self.fields)
                issues.append(
                    Issue(index, label, self.rule_id, self.dimension, actual, self.message)
                )
        return RuleResult(issues, checks)


def _numeric_pair(row: Row, left: str, right: str) -> tuple[float, float] | None:
    try:
        return float(str(row[left]).strip()), float(str(row[right]).strip())
    except (TypeError, ValueError):
        return None


def numeric_le(left: str, right: str, rule_id: str | None = None) -> CrossFieldRule:
    """Cross-field rule: float(left) <= float(right).

    Non-numeric values count as inconsistent (an issue is reported)
    instead of raising, so dirty data is flagged rather than crashing
    the check.
    """

    def predicate(row: Row) -> bool:
        pair = _numeric_pair(row, left, right)
        return pair is not None and pair[0] <= pair[1]

    return CrossFieldRule(
        rule_id or f"le:{left}<={right}",
        (left, right),
        predicate,
        f"{left} must be <= {right}",
    )


def implies_not_null(when_field: str, when_value: object, then_field: str) -> CrossFieldRule:
    """Cross-field rule: when when_field == when_value, then_field is required.

    Implemented as its own rule because the "required" field may be missing,
    which CrossFieldRule would otherwise skip.
    """

    class _Implies(CrossFieldRule):
        def row_checks(self, row: Row) -> int:
            return 0 if is_missing(row.get(when_field)) else 1

        def checks_column(self, rows: Sequence[Row]) -> list[int]:
            missing = is_missing
            return [0 if missing(row.get(when_field)) else 1 for row in rows]

        def evaluate(self, rows: Sequence[Row]) -> RuleResult:
            issues: list[Issue] = []
            checks = 0
            for index, row in enumerate(rows, start=1):
                if is_missing(row.get(when_field)):
                    continue
                checks += 1
                if row.get(when_field) == when_value and is_missing(row.get(then_field)):
                    issues.append(
                        Issue(index, then_field, self.rule_id, self.dimension,
                              row.get(then_field),
                              f"{then_field} is required when {when_field}={when_value!r}")
                    )
            return RuleResult(issues, checks)

    return _Implies(
        f"implies:{when_field}={when_value}->{then_field}",
        (when_field, then_field),
        lambda row: True,
        f"{then_field} is required when {when_field}={when_value!r}",
    )


def strip_lower(text: str) -> str:
    """Canonical form helper: trimmed, lower-cased text."""
    return text.strip().lower()


def normalize_date(text: str) -> str:
    """Canonical form helper: YYYY/MM/DD or YYYY.MM.DD -> YYYY-MM-DD."""
    cleaned = text.strip().replace("/", "-").replace(".", "-")
    parts = cleaned.split("-")
    if len(parts) == 3 and all(p.isdigit() for p in parts):
        year, month, day = parts
        return f"{int(year):04d}-{int(month):02d}-{int(day):02d}"
    return cleaned
