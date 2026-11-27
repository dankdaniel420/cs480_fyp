"""
SCRUM-197: replay-evaluation scoring, pure and transport-free.

One evaluation unit is one decision the detector/judge made (or should have
made). A unit carries whether an alert was predicted and whether the ground
truth says a real incident occurred. From those, precision, recall and the
false-alarm rate are computed the same way SCRUM-196 defines them (FP ÷
(TP + FP)), and recall uses TP ÷ (TP + FN). Undefined denominators are `None`,
never a fabricated zero or one.

This is the scoring core the one-command replay will reuse; the replay itself
needs the historical dataset, the unchanged detector pipeline and the tuned
policy, which are outside this module.
"""

from dataclasses import dataclass

from app.domain.suggestions import confirms


@dataclass(frozen=True)
class EvaluationUnit:
    key: str
    predicted_alert: bool
    ground_truth_incident: bool


@dataclass(frozen=True)
class BinaryMetrics:
    tp: int
    fp: int
    fn: int
    tn: int
    precision: float | None
    recall: float | None
    false_alarm_rate: float | None


def _ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator > 0 else None


def evaluate(units: list[EvaluationUnit]) -> BinaryMetrics:
    tp = sum(1 for u in units if u.predicted_alert and u.ground_truth_incident)
    fp = sum(1 for u in units if u.predicted_alert and not u.ground_truth_incident)
    fn = sum(1 for u in units if not u.predicted_alert and u.ground_truth_incident)
    tn = sum(1 for u in units if not u.predicted_alert and not u.ground_truth_incident)
    return BinaryMetrics(
        tp=tp,
        fp=fp,
        fn=fn,
        tn=tn,
        precision=_ratio(tp, tp + fp),
        recall=_ratio(tp, tp + fn),
        false_alarm_rate=_ratio(fp, tp + fp),
    )


def aggregate_fleet(metrics: list[BinaryMetrics]) -> BinaryMetrics:
    """Fleet metrics aggregate counts first, then compute ratios."""
    tp = sum(m.tp for m in metrics)
    fp = sum(m.fp for m in metrics)
    fn = sum(m.fn for m in metrics)
    tn = sum(m.tn for m in metrics)
    return BinaryMetrics(
        tp=tp,
        fp=fp,
        fn=fn,
        tn=tn,
        precision=_ratio(tp, tp + fp),
        recall=_ratio(tp, tp + fn),
        false_alarm_rate=_ratio(fp, tp + fp),
    )


def predicted_alerts(scores: list[float], threshold: float) -> list[bool]:
    """The production decision predicate applied to each score, in order."""
    return [confirms(score, threshold) for score in scores]


def alert_change(before: int, after: int) -> tuple[int, float | None]:
    """Absolute and percentage change (after - before). Percentage is None
    when the baseline has no alerts."""
    absolute = after - before
    percentage = (absolute / before) if before > 0 else None
    return absolute, percentage


def recall_declined(before: BinaryMetrics, after: BinaryMetrics) -> bool:
    """True when held-out recall fell. None values are treated as no change,
    never as a decline to be suppressed."""
    if before.recall is None or after.recall is None:
        return False
    return after.recall < before.recall
