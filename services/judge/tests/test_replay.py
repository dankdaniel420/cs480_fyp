"""SCRUM-197: hand-checkable scoring fixtures for the replay evaluation."""

from app.domain.replay import (
    BinaryMetrics,
    EvaluationUnit,
    aggregate_fleet,
    alert_change,
    evaluate,
    predicted_alerts,
    recall_declined,
)


def test_evaluate_counts_and_ratios():
    units = [
        EvaluationUnit("a", True, True),  # TP
        EvaluationUnit("b", True, False),  # FP
        EvaluationUnit("c", False, True),  # FN
        EvaluationUnit("d", False, False),  # TN
        EvaluationUnit("e", True, True),  # TP
        EvaluationUnit("f", False, False),  # TN
    ]
    metrics = evaluate(units)
    assert (metrics.tp, metrics.fp, metrics.fn, metrics.tn) == (2, 1, 1, 2)
    assert metrics.precision == 2 / 3
    assert metrics.recall == 2 / 3
    assert metrics.false_alarm_rate == 1 / 3


def test_undefined_denominators_are_none_not_zero():
    no_alerts = evaluate([EvaluationUnit("a", False, True)])
    assert no_alerts.precision is None
    assert no_alerts.false_alarm_rate is None
    assert no_alerts.recall == 0.0

    no_incidents = evaluate([EvaluationUnit("a", True, False)])
    assert no_incidents.recall is None
    assert no_incidents.false_alarm_rate == 1.0


def test_fleet_aggregation_sums_then_ratios():
    first = evaluate([EvaluationUnit("a", True, True), EvaluationUnit("b", True, False)])
    second = evaluate([EvaluationUnit("c", False, True)])
    fleet = aggregate_fleet([first, second])
    assert (fleet.tp, fleet.fp, fleet.fn) == (1, 1, 1)
    assert fleet.precision == 1 / 2
    assert fleet.recall == 1 / 2


def test_predicted_alerts_match_the_production_predicate():
    assert predicted_alerts([0.9, 0.5, 0.8], 0.8) == [True, False, True]


def test_alert_change_absolute_and_percentage():
    assert alert_change(10, 6) == (-4, -0.4)
    assert alert_change(0, 3) == (3, None)
    assert alert_change(5, 5) == (0, 0.0)


def test_recall_decline_is_detected_and_not_fabricated():
    healthy = BinaryMetrics(tp=10, fp=0, fn=0, tn=0, precision=1.0, recall=1.0, false_alarm_rate=0.0)
    declined = BinaryMetrics(tp=8, fp=0, fn=2, tn=0, precision=1.0, recall=0.8, false_alarm_rate=0.0)
    assert recall_declined(healthy, declined) is True
    assert recall_declined(declined, healthy) is False

    unknown = BinaryMetrics(tp=0, fp=0, fn=0, tn=0, precision=None, recall=None, false_alarm_rate=None)
    assert recall_declined(healthy, unknown) is False
