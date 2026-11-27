"""An incident's activity: every derived rule, and how stored and derived entries interleave."""

import uuid
from datetime import datetime, timedelta, timezone

from app.domain.activity import timeline
from app.domain.incidents import advance
from app.schemas import FeedbackHistoryEntry, JudgeResult, StoredEvent

T0 = datetime(2026, 11, 1, 9, 0, tzinfo=timezone.utc)


def at(minutes: int) -> datetime:
    return T0 + timedelta(minutes=minutes)


def flag(score: float, minutes: int, source: str = "prediction") -> JudgeResult:
    return JudgeResult(
        id=uuid.uuid4(),
        host="srv-a",
        verdict="confirmed" if score >= 0.8 else "inconclusive",
        reason="r",
        confidence=score,
        score=score,
        source_service=source,
        source_id="s",
        created_at=at(minutes),
    )


def run(*flags: JudgeResult):
    """The incident and stored verdicts after these flags, as record() would leave them."""
    incident, stored = None, []
    for f in flags:
        incident, event = advance(incident, f)
        stored.append(f.model_copy(update={"incident_id": incident.id, "incident_event": event}))
    return incident, stored


def label(revision: int, minutes: int, name: str = "Olive", value: str = "real_incident", note=None, basis="operator"):
    return FeedbackHistoryEntry(
        revision=revision, label=value, note=note, basis=basis, actor_id="u", actor_name=name, created_at=at(minutes)
    )


def event(incident, kind: str, minutes: int, name: str | None = "Olive", note=None) -> StoredEvent:
    return StoredEvent(
        id=uuid.uuid4(), incident_id=incident.id, kind=kind, at=at(minutes), actor_id="u", actor_name=name, note=note
    )


def kinds(entries) -> list[str]:
    return [e.kind for e in entries]


def test_a_confirmed_first_flag_is_just_opened_with_the_first_verdicts_facts():
    incident, verdicts = run(flag(0.9, 0))

    [opened] = timeline(incident, verdicts, [], [])

    assert (opened.kind, opened.at, opened.actor_name) == ("opened", at(0), None)
    assert opened.id == f"opened:{verdicts[0].id}"
    assert opened.meta == {"source": "prediction", "score": 0.9, "severity": "confirmed"}


def test_confirmed_appears_only_when_later_than_opened():
    incident, verdicts = run(flag(0.5, 0), flag(0.9, 10))

    entries = timeline(incident, verdicts, [], [])

    assert kinds(entries) == ["opened", "confirmed"]
    assert entries[1].at == at(10) and entries[1].id == f"confirmed:{incident.id}"


def test_the_confirming_verdict_is_not_also_escalated_but_a_later_worsening_is():
    incident, verdicts = run(flag(0.5, 0), flag(0.9, 10), flag(1.0, 20))

    entries = timeline(incident, verdicts, [], [])

    assert kinds(entries) == ["opened", "confirmed", "escalated"]
    assert entries[2].at == at(20) and entries[2].meta == {"source": "prediction", "score": 1.0}


def test_a_repeat_adds_nothing():
    incident, verdicts = run(flag(0.9, 0), flag(0.9, 15), flag(0.9, 30))

    assert kinds(timeline(incident, verdicts, [], [])) == ["opened"]


def test_every_label_revision_appears_with_its_labeller_and_note():
    incident, verdicts = run(flag(0.9, 0))
    labels = [label(1, 5, note="looks real"), label(2, 8, "Ada", "false_alarm", basis="suggested")]

    first, second = timeline(incident, verdicts, labels, [])[1:]

    assert (first.id, first.actor_name, first.note, first.meta) == (
        "labelled:1",
        "Olive",
        "looks real",
        {"label": "real_incident", "basis": "operator"},
    )
    assert (second.id, second.actor_name, second.meta) == ("labelled:2", "Ada", {"label": "false_alarm", "basis": "suggested"})


def test_a_quiet_close_appears_at_the_time_it_went_quiet():
    incident, verdicts = run(flag(0.9, 0))
    incident = incident.model_copy(update={"status": "resolved", "resolution": "quiet", "resolved_at": at(30)})

    entries = timeline(incident, verdicts, [], [])

    assert kinds(entries) == ["opened", "went_quiet"]
    assert entries[1].at == at(30) and entries[1].actor_name is None


def test_a_manual_resolve_is_the_stored_row_only():
    incident, verdicts = run(flag(0.9, 0))
    resolved = event(incident, "resolved", 20, note="fixed")
    incident = incident.model_copy(update={"status": "resolved", "resolution": "manual", "resolved_at": at(20)})

    entries = timeline(incident, verdicts, [], [resolved])

    assert kinds(entries) == ["opened", "resolved"]
    assert (entries[1].id, entries[1].actor_name, entries[1].note) == (str(resolved.id), "Olive", "fixed")


def test_stored_and_derived_entries_interleave_in_time_order():
    incident, verdicts = run(flag(0.5, 0), flag(0.9, 10))
    ack = event(incident, "acknowledged", 12, note="on it")
    unack = event(incident, "unacknowledged", 14)
    again = event(incident, "acknowledged", 16, "Ada")

    entries = timeline(incident, verdicts, [label(1, 15)], [again, ack, unack])

    assert kinds(entries) == ["opened", "confirmed", "acknowledged", "unacknowledged", "labelled", "acknowledged"]
    assert [e.at for e in entries] == sorted(e.at for e in entries)


def test_entries_at_one_instant_come_out_in_the_documented_order():
    incident, verdicts = run(flag(0.9, 0))
    same = [event(incident, "resolved", 0), event(incident, "acknowledged", 0), event(incident, "commented", 0)]

    assert kinds(timeline(incident, verdicts, [label(1, 0)], same)) == [
        "opened",
        "labelled",
        "acknowledged",
        "commented",
        "resolved",
    ]


def test_an_incident_without_verdicts_has_no_opened_entry():
    incident, _ = run(flag(0.9, 0))

    assert timeline(incident, [], [], []) == []
