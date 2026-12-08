"""Weighted quality scoring: dimension scores, overall score, grade."""
from __future__ import annotations

from dataclasses import dataclass

from .rules import DIMENSIONS

DEFAULT_WEIGHTS: dict[str, float] = {
    "completeness": 0.30,
    "uniqueness": 0.25,
    "consistency": 0.20,
    "validity": 0.25,
}


@dataclass(frozen=True)
class DimensionStat:
    dimension: str
    checks: int
    issues: int

    @property
    def raw_score(self) -> float:
        """Unrounded pass rate * 100 (100 when there were no checks)."""
        if self.checks <= 0:
            return 100.0
        return 100.0 * (1.0 - self.issues / self.checks)

    @property
    def score(self) -> float:
        """100 when there were no checks or no issues; else pass rate * 100."""
        return round(self.raw_score, 2)


def grade_for(score: float) -> str:
    if score >= 95:
        return "A"
    if score >= 85:
        return "B"
    if score >= 70:
        return "C"
    if score >= 50:
        return "D"
    return "F"


def normalize_weights(weights: dict[str, float] | None) -> dict[str, float]:
    merged = dict(DEFAULT_WEIGHTS)
    if weights:
        unknown = set(weights) - set(DIMENSIONS)
        if unknown:
            raise ValueError(f"unknown dimensions: {sorted(unknown)}")
        merged.update(weights)
    if any(w < 0 for w in merged.values()):
        raise ValueError("weights must be non-negative")
    total = sum(merged.values())
    if total <= 0:
        raise ValueError("weights must sum to a positive value")
    return {k: v / total for k, v in merged.items()}


def overall_score(stats: dict[str, DimensionStat], weights: dict[str, float] | None = None) -> float:
    """Weighted average of dimension scores (dimensions with checks only).

    Dimensions without any check are excluded and the remaining weights
    are renormalized, so a dataset checked only for completeness is not
    rewarded or punished for unchecked dimensions.
    """
    normalized = normalize_weights(weights)
    active = {d: s for d, s in stats.items() if s.checks > 0}
    if not active:
        return 100.0
    weight_sum = sum(normalized[d] for d in sorted(active))
    if weight_sum <= 0:
        # All active dimensions have zero weight: fall back to plain average.
        return round(sum(active[d].raw_score for d in sorted(active)) / len(active), 2)
    total = sum(normalized[d] * active[d].raw_score for d in sorted(active))
    return round(total / weight_sum, 2)
