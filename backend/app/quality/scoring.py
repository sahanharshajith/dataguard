"""Transparent dimension and overall quality scoring."""

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from app.models.enums import QualityDimension, RuleResultStatus
from app.models.quality import QualityRule
from app.quality.runner import RuleExecutionResult

DEFAULT_WEIGHTS: dict[str, float] = {
    QualityDimension.COMPLETENESS.value: 0.25,
    QualityDimension.UNIQUENESS.value: 0.25,
    QualityDimension.VALIDITY.value: 0.25,
    QualityDimension.CONSISTENCY.value: 0.25,
}

_TWO_PLACES = Decimal("0.01")


def _q2(value: Decimal) -> Decimal:
    return value.quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class QualityScores:
    """Computed scores ready to store on QualityValidationRun."""

    quality_score: Decimal | None
    completeness_score: Decimal | None
    uniqueness_score: Decimal | None
    validity_score: Decimal | None
    consistency_score: Decimal | None
    scoring_weights: dict[str, float]


def rule_score(result: RuleExecutionResult) -> Decimal:
    """Convert a single rule execution result into a 0..100 score."""
    if result.status == RuleResultStatus.ERROR:
        return Decimal("0.00")
    if result.failed_percent is not None:
        return _q2(max(Decimal("0.00"), Decimal("100.00") - result.failed_percent))
    return Decimal("100.00") if result.status == RuleResultStatus.PASSED else Decimal("0.00")


def compute_scores(
    rules: list[QualityRule],
    results: list[RuleExecutionResult],
    weights: dict[str, float] | None = None,
) -> QualityScores:
    """Compute per-dimension scores and the weighted overall quality score."""
    active_weights = dict(DEFAULT_WEIGHTS)
    if weights:
        for key, val in weights.items():
            if key in active_weights:
                active_weights[key] = float(val)

    rule_by_id = {r.id: r for r in rules}
    by_dimension: dict[str, list[Decimal]] = {dim.value: [] for dim in QualityDimension}

    for res in results:
        rule = rule_by_id.get(res.rule_id)
        if rule is None:
            continue
        by_dimension[rule.dimension].append(rule_score(res))

    dim_scores: dict[str, Decimal | None] = {}
    for dim, scores in by_dimension.items():
        if scores:
            dim_scores[dim] = _q2(sum(scores) / Decimal(len(scores)))
        else:
            dim_scores[dim] = None

    weighted_sum = Decimal("0")
    weight_total = Decimal("0")
    for dim, score in dim_scores.items():
        if score is not None:
            w = Decimal(str(active_weights.get(dim, 0.0)))
            if w > 0:
                weighted_sum += score * w
                weight_total += w

    overall = _q2(weighted_sum / weight_total) if weight_total > 0 else None

    return QualityScores(
        quality_score=overall,
        completeness_score=dim_scores[QualityDimension.COMPLETENESS.value],
        uniqueness_score=dim_scores[QualityDimension.UNIQUENESS.value],
        validity_score=dim_scores[QualityDimension.VALIDITY.value],
        consistency_score=dim_scores[QualityDimension.CONSISTENCY.value],
        scoring_weights=active_weights,
    )