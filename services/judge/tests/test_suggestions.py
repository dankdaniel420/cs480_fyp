"""SCRUM-194: the pure suggestion algorithm, exercised against the handoff's cases."""

import math
import uuid
from datetime import datetime

from app.domain.suggestions import (
    LabelledVerdict,
    ScoredVerdict,
    SuggestionParams,
    compute_suggestion,
    confirms,
    labelled_incidents,
    suggestions_for_hosts,
)


def test_confirm_is_inclusive():
    assert confirms(0.8, 0.8) is True
    assert confirms(0.799, 0.8) is False


def test_minimum_labels_and_exactly_n():
    params = SuggestionParams(min_labels=10)
    below = compute_suggestion("h", [0.9] * 5, [0.55] * 4, 0.5, params)
    assert below.suggested_threshold is None
    assert below.diagnostic

    exactly = compute_suggestion("h", [0.9] * 5, [0.55] * 5, 0.5, params)
    assert exactly.suggested_threshold is not None
    assert exactly.labels_used == 10


def test_handoff_fixture_high_reals_suppresses_false_alarms():
    # Real >= 0.80; false 0.52..0.59; current 0.50 -> candidate 0.60.
    result = compute_suggestion("h", [0.80, 0.82, 0.85, 0.90, 0.95], [0.52, 0.54, 0.56, 0.58, 0.59], 0.5)
    assert result.suggested_threshold == 0.60
    assert result.expected_alert_count_change == -5
    assert result.labelled_alerts_before == 10
    assert result.labelled_alerts_after == 5


def test_handoff_fixture_lowest_real_becomes_candidate():
    # Lowest real 0.55; false 0.53 -> candidate 0.55, real still confirmed.
    result = compute_suggestion("h", [0.55, 0.60, 0.65, 0.70, 0.75], [0.53, 0.53, 0.53, 0.53, 0.53], 0.5)
    assert result.suggested_threshold == 0.55
    assert result.expected_alert_count_change == -5


def test_handoff_fixture_no_beneficial_safe_suggestion():
    # Lowest real 0.50; false 0.52 -> raising to suppress 0.52 would drop 0.50.
    result = compute_suggestion("h", [0.50, 0.60, 0.70, 0.80, 0.90], [0.52, 0.53, 0.54, 0.55, 0.56], 0.5)
    assert result.suggested_threshold is None
    assert result.diagnostic


def test_no_false_alarms_gives_no_suggestion():
    result = compute_suggestion("h", [0.9] * 10, [], 0.5)
    assert result.suggested_threshold is None
    assert result.diagnostic


def test_no_real_incidents_may_offer_bounded_raise_with_caveat():
    result = compute_suggestion("h", [], [0.55] * 10, 0.5)
    assert result.suggested_threshold == 0.6  # bounded by current + step
    assert result.real_incident_labels == 0
    assert result.diagnostic  # recall preservation not established


def test_step_cap_limits_movement():
    # False alarms as high as 0.59, current 0.5: the raise cannot exceed 0.60.
    result = compute_suggestion("h", [0.99] * 5, [0.59] * 5, 0.5)
    assert result.suggested_threshold == 0.60


def test_hard_bounds_are_respected():
    # Even with high real scores, the candidate never exceeds bound_high.
    result = compute_suggestion("h", [0.99] * 5, [0.92] * 5, 0.9, SuggestionParams(step=0.1, bound_high=0.95))
    assert result.suggested_threshold == 0.95


def test_equality_at_the_boundary_keeps_the_real_incident():
    # A real incident exactly at the candidate stays confirmed (inclusive).
    result = compute_suggestion("h", [0.60, 0.70, 0.80, 0.85, 0.90], [0.52, 0.53, 0.54, 0.55, 0.56], 0.5)
    assert result.suggested_threshold == 0.60
    assert result.labelled_alerts_after == 5  # the five reals only


def test_impossible_safety_is_no_suggestion():
    # A real incident below every allowed threshold cannot be preserved.
    result = compute_suggestion("h", [0.04, 0.9, 0.9, 0.9, 0.9], [0.6] * 5, 0.5)
    assert result.suggested_threshold is None
    assert result.diagnostic


def test_lower_threshold_is_never_emitted():
    # All false alarms are already inconclusive; raising suppresses nothing.
    result = compute_suggestion("h", [0.9] * 5, [0.7] * 5, 0.8)
    assert result.suggested_threshold is None


def test_current_threshold_above_bounds_is_no_suggestion():
    result = compute_suggestion("h", [0.98] * 5, [0.97] * 5, 0.99)
    assert result.suggested_threshold is None
    assert result.diagnostic


def test_current_threshold_below_bounds_raises_within_step():
    result = compute_suggestion("h", [0.9] * 5, [0.05, 0.06, 0.07, 0.08, 0.09], 0.03)
    assert result.suggested_threshold == 0.13  # bound_low..current+step


def test_suggestions_for_hosts_groups_and_reports_missing_scores():
    records = [
        LabelledVerdict(
            verdict_id=uuid.uuid4(), host="a", score=0.9, label="real_incident", revision=1, labelled_at=datetime(2026, 1, 1)
        ),
        LabelledVerdict(
            verdict_id=uuid.uuid4(), host="b", score=None, label="real_incident", revision=1, labelled_at=datetime(2026, 1, 1)
        ),
    ]
    results = {s.host: s for s in suggestions_for_hosts(records, 0.5)}
    assert results["b"].suggested_threshold is None
    assert "no finite decision input" in (results["b"].diagnostic or "")


def test_missing_and_nonfinite_scores_are_insufficient_evidence():
    records = [
        LabelledVerdict(
            verdict_id=uuid.uuid4(),
            host="a",
            score=float("nan"),
            label="false_alarm",
            revision=1,
            labelled_at=datetime(2026, 1, 1),
        ),
    ]
    results = suggestions_for_hosts(records, 0.5)
    assert results[0].suggested_threshold is None
    assert results[0].diagnostic


def test_an_incident_is_one_labelled_record_scored_by_its_highest_verdict():
    incident, other = uuid.uuid4(), uuid.uuid4()
    at = datetime(2026, 1, 1)
    verdicts = [
        ScoredVerdict(uuid.uuid4(), incident, "a", 0.6, "false_alarm", 2, at),
        ScoredVerdict(uuid.uuid4(), incident, "a", 0.8, None, None, None),
        ScoredVerdict(uuid.uuid4(), incident, "a", 0.7, "real_incident", 1, at),  # a stale copy, not the label
        ScoredVerdict(uuid.uuid4(), other, "a", 0.9, None, None, None),  # unlabelled incident
        ScoredVerdict(uuid.uuid4(), None, "b", 0.95, "real_incident", 1, at),  # from before incidents
        ScoredVerdict(uuid.uuid4(), uuid.uuid4(), "c", None, "false_alarm", 1, at),
    ]

    records = {r.host: r for r in labelled_incidents(verdicts)}

    assert len(records) == 3
    assert (records["a"].verdict_id, records["a"].label, records["a"].score) == (verdicts[0].verdict_id, "false_alarm", 0.8)
    assert records["b"].score == 0.95
    assert records["c"].score is None


def test_finite_check_rejects_infinity():
    assert math.isfinite(float("inf")) is False
