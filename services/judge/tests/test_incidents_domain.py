"""The grouping rule: what a new verdict does to its host's incident."""

import uuid
from datetime import datetime, timedelta, timezone

from app.domain.incidents import advance, close_quietly, is_quiet
from app.schemas import JudgeResult

T0 = datetime(2026, 10, 4, 1, 0, tzinfo=timezone.utc)


def verdict(score: float, *, source: str = "prediction", minutes: int = 0) -> JudgeResult:
    return JudgeResult(
        id=uuid.uuid4(),
        host="srv-a",
        verdict="confirmed" if score >= 0.8 else "inconclusive",
        reason="r",
        confidence=score,
        score=score,
        source_service=source,
        source_id="s",
        created_at=T0 + timedelta(minutes=minutes),
    )


def test_the_first_flag_opens_an_incident():
    first = verdict(0.85)
    incident, event = advance(None, first)
    assert event == "opened"
    assert (incident.flag_count, incident.severity, incident.lead_verdict_id) == (1, "confirmed", first.id)


def test_the_same_alert_every_cadence_is_a_repeat():
    incident, _ = advance(None, verdict(0.85))
    for minutes in (15, 30, 45):
        incident, event = advance(incident, verdict(0.88, minutes=minutes))
        assert event == "repeat"
    assert incident.flag_count == 4 and incident.peak_score == 0.88
    assert incident.last_flag_at == T0 + timedelta(minutes=45)


def test_becoming_confirmed_escalates():
    incident, _ = advance(None, verdict(0.6))
    confirming = verdict(0.82, minutes=15)
    incident, event = advance(incident, confirming)
    assert event == "escalated"
    assert incident.severity == "confirmed" and incident.confirmed_at == confirming.created_at
    assert incident.lead_verdict_id == confirming.id


def test_another_model_seeing_it_escalates():
    incident, _ = advance(None, verdict(0.85))
    incident, event = advance(incident, verdict(0.85, source="detection", minutes=15))
    assert event == "escalated" and incident.sources == ["prediction", "detection"]


def test_a_markedly_higher_score_escalates_once():
    incident, _ = advance(None, verdict(0.82))
    incident, event = advance(incident, verdict(0.93, minutes=15))
    assert event == "escalated"
    # The bar moves with it: 0.95 is not markedly above 0.93.
    incident, event = advance(incident, verdict(0.95, minutes=30))
    assert event == "repeat"


def test_a_later_inconclusive_verdict_does_not_displace_a_confirmed_lead():
    first = verdict(0.85)
    incident, _ = advance(None, first)
    incident, event = advance(incident, verdict(0.4, source="detection", minutes=15))
    assert event == "escalated" and incident.lead_verdict_id == first.id


def test_an_incident_goes_quiet_at_the_end_of_its_quiet_period():
    incident, _ = advance(None, verdict(0.85))
    quiet = timedelta(minutes=30)
    assert not is_quiet(incident, T0 + timedelta(minutes=29), quiet)
    assert is_quiet(incident, T0 + timedelta(minutes=31), quiet)
    closed = close_quietly(incident, quiet)
    assert (closed.status, closed.resolution, closed.resolved_at) == ("resolved", "quiet", T0 + quiet)


def test_a_reopened_incident_is_quiet_from_the_reopen_not_the_last_flag():
    incident, _ = advance(None, verdict(0.85))
    quiet = timedelta(minutes=30)
    reopened = incident.model_copy(update={"reopened_at": T0 + timedelta(hours=3)})
    # The last flag is three hours old, but it was reopened a minute ago.
    assert not is_quiet(reopened, T0 + timedelta(hours=3, minutes=29), quiet)
    assert is_quiet(reopened, T0 + timedelta(hours=3, minutes=31), quiet)
    assert close_quietly(reopened, quiet).resolved_at == T0 + timedelta(hours=3) + quiet


def test_a_flag_after_the_reopen_still_counts_for_the_quiet_period():
    incident, _ = advance(None, verdict(0.85))
    reopened = incident.model_copy(
        update={"reopened_at": T0 + timedelta(minutes=5), "last_flag_at": T0 + timedelta(minutes=20)}
    )
    assert close_quietly(reopened, timedelta(minutes=30)).resolved_at == T0 + timedelta(minutes=50)
