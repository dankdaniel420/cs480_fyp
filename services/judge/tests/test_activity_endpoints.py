"""GET /incidents/{id}/activity, and the events that acknowledge, un-acknowledge and resolve leave behind."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from app.schemas import JudgeResult

FLAG = {"host": "srv-ldn-014", "source_service": "detection", "source_id": "det-1", "score": 0.9}
ENTRY_FIELDS = {"id", "kind", "at", "actor_name", "note", "meta"}


@pytest.fixture
def flagged(client) -> dict:
    return client.post("/submit", json=FLAG).json()


def activity(client, flagged) -> list[dict]:
    response = client.get(f"/incidents/{flagged['incident_id']}/activity")
    assert response.status_code == 200, response.text
    return response.json()


def kinds(entries) -> list[str]:
    return [e["kind"] for e in entries]


def test_a_new_incident_has_one_opened_entry_and_the_read_needs_no_token(client, flagged):
    [opened] = activity(client, flagged)

    assert opened["kind"] == "opened" and opened["actor_name"] is None
    assert opened["meta"] == {"source": "detection", "score": 0.9, "severity": "confirmed"}


def test_acknowledge_label_label_resolve_read_back_in_time_order(client, act_as, operator, flagged):
    act_as(operator)
    client.post(f"/verdicts/{flagged['id']}/acknowledgement", json={"note": "on it"})
    client.post(f"/verdicts/{flagged['id']}/feedback", json={"label": "false_alarm"})
    client.post(f"/verdicts/{flagged['id']}/feedback", json={"label": "real_incident", "note": "second thoughts"})
    client.post(f"/incidents/{flagged['incident_id']}/resolution")

    entries = activity(client, flagged)

    assert kinds(entries) == ["opened", "acknowledged", "labelled", "labelled", "resolved"]
    assert [e["at"] for e in entries] == sorted(e["at"] for e in entries)
    assert (entries[1]["actor_name"], entries[1]["note"]) == (operator.name, "on it")
    assert [e["meta"]["label"] for e in entries[2:4]] == ["false_alarm", "real_incident"]
    assert entries[3]["note"] == "second thoughts"
    assert entries[4]["actor_name"] == operator.name
    assert all(set(e) == ENTRY_FIELDS for e in entries)


def test_unacknowledge_then_another_user_acknowledges_gives_three_ownership_entries(client, act_as, operator, admin, flagged):
    act_as(operator)
    client.post(f"/verdicts/{flagged['id']}/acknowledgement")
    client.delete(f"/verdicts/{flagged['id']}/acknowledgement")
    act_as(admin)
    client.post(f"/verdicts/{flagged['id']}/acknowledgement", json={"note": "mine now"})

    ownership = [e for e in activity(client, flagged) if e["kind"] in {"acknowledged", "unacknowledged"}]

    assert [(e["kind"], e["actor_name"]) for e in ownership] == [
        ("acknowledged", operator.name),
        ("unacknowledged", operator.name),
        ("acknowledged", admin.name),
    ]
    assert ownership[2]["note"] == "mine now"


def test_only_a_real_change_writes_an_event(client, act_as, operator, admin, flagged):
    act_as(operator)
    client.post(f"/verdicts/{flagged['id']}/acknowledgement")
    client.post(f"/verdicts/{flagged['id']}/acknowledgement")  # the same user retrying
    act_as(admin)
    assert client.post(f"/verdicts/{flagged['id']}/acknowledgement").status_code == 409  # lost the race
    client.delete(f"/verdicts/{flagged['id']}/acknowledgement")
    client.delete(f"/verdicts/{flagged['id']}/acknowledgement")  # nothing to clear
    client.post(f"/incidents/{flagged['incident_id']}/resolution")
    client.post(f"/incidents/{flagged['incident_id']}/resolution")  # already resolved

    assert kinds(activity(client, flagged)) == ["opened", "acknowledged", "unacknowledged", "resolved"]


def test_a_verdict_without_an_incident_writes_no_event(client, act_as, operator, repository):
    old = repository.add(
        JudgeResult(
            id=uuid.uuid4(),
            host="srv-old",
            verdict="confirmed",
            reason="r",
            confidence=0.9,
            source_service="detection",
            source_id="s",
            created_at=datetime.now(timezone.utc),
        )
    )
    act_as(operator)

    assert client.post(f"/verdicts/{old.id}/acknowledgement").status_code == 200
    assert client.delete(f"/verdicts/{old.id}/acknowledgement").status_code == 200
    assert repository._events == []


def test_a_quiet_close_is_derived(client, flagged, repository):
    incident = repository._incidents[uuid.UUID(flagged["incident_id"])]
    hour = timedelta(hours=1)  # the whole incident, not just its last flag, happened an hour ago
    repository._incidents[incident.id] = incident.model_copy(
        update={
            "opened_at": incident.opened_at - hour,
            "confirmed_at": incident.confirmed_at - hour,
            "last_flag_at": incident.last_flag_at - hour,
        }
    )

    entries = activity(client, flagged)

    assert kinds(entries) == ["opened", "went_quiet"]
    assert entries[1]["actor_name"] is None


def test_escalation_shows_with_the_score_that_caused_it(client):
    first = client.post("/submit", json={**FLAG, "score": 0.5}).json()
    client.post("/submit", json={**FLAG, "score": 0.9})
    client.post("/submit", json={**FLAG, "score": 1.0})

    entries = activity(client, first)

    assert kinds(entries) == ["opened", "confirmed", "escalated"]
    assert entries[2]["meta"] == {"source": "detection", "score": 1.0}


def test_an_unknown_incident_is_404_and_a_bad_id_422(client):
    assert client.get(f"/incidents/{uuid.uuid4()}/activity").status_code == 404
    assert client.get("/incidents/not-a-uuid/activity").status_code == 422


def test_a_demo_reset_incident_is_404(client):
    injected = client.post("/submit", json={**FLAG, "host": "srv-sim-1", "source_id": "blob-inject-1"}).json()
    assert client.get(f"/incidents/{injected['incident_id']}/activity").status_code == 200

    client.post("/demo/reset")

    assert client.get(f"/incidents/{injected['incident_id']}/activity").status_code == 404
