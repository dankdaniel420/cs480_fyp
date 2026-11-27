"""The label queue, counter and export, and `basis` on a label, over the in-memory repository."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest

DAY = datetime(2026, 5, 30, tzinfo=timezone.utc)


def iso(hour: float) -> str:
    return (DAY + timedelta(hours=hour)).strftime("%Y-%m-%dT%H:%M:%SZ")


def breach(client, host: str, since: float) -> None:
    """The readings show a sustained breach on `host` from hour `since`, with nobody having been warned."""
    body = {
        "source_id": f"b-{uuid.uuid4().hex[:6]}",
        "origin": iso(since + 0.25),
        "horizon_h": 4,
        "flag_score": 0.5,
        "hosts": [
            {
                "host": host,
                "will_breach": True,
                "breach_score": 0.95,
                "breaching_metrics": ["Avg_CPU"],
                "metrics": [
                    {
                        "metric": "Avg_CPU",
                        "threshold": 80.0,
                        "breach": {"1h": 0.95, "4h": 0.95, "12h": 0.95},
                        "breached_since": iso(since),
                        "forecast": [{"time": iso(since + 1), "p10": 85.0, "p50": 90.0, "p90": 95.0}],
                    }
                ],
            }
        ],
    }
    assert client.post("/forecasts", json=body).status_code == 201


def flag(client, host: str, observed: float = 16, score: float = 0.9, source: str = "detection", **change) -> dict:
    body = {
        "host": host,
        "source_service": source,
        "source_id": f"s-{uuid.uuid4().hex[:6]}",
        "score": score,
        "observed_at": iso(observed),
        **change,
    }
    response = client.post("/submit", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def resolved(client, host: str, **kwargs) -> dict:
    verdict = flag(client, host, **kwargs)
    assert client.post(f"/incidents/{verdict['incident_id']}/resolution").status_code == 200
    return verdict


@pytest.fixture()
def ops(act_as, operator):
    act_as(operator)


def test_the_queue_lists_resolved_confirmed_unlabelled_incidents_with_their_evidence(client, ops):
    followed = resolved(client, "a.ldn.x", observed=16)
    plain = resolved(client, "b.ldn.x", observed=16)
    labelled = resolved(client, "c.ldn.x")
    client.post(f"/verdicts/{labelled['id']}/feedback", json={"label": "real_incident"})
    resolved(client, "d.ldn.x", score=0.5)  # inconclusive
    flag(client, "e.ldn.x")  # still open
    resolved(client, "f.tst.x")  # test site
    resolved(client, "g.ldn.x", source_id="inject-1")  # simulated
    breach(client, "a.ldn.x", since=16.5)

    body = client.get("/labels/queue").json()

    assert body["waiting"] == 2
    rows = {row["host"]: row for row in body["rows"]}
    assert set(rows) == {"a.ldn.x", "b.ldn.x"}
    assert rows["a.ldn.x"]["incident_id"] == followed["incident_id"]
    assert rows["a.ldn.x"]["lead_verdict_id"] == followed["id"]
    assert rows["a.ldn.x"]["evidence"]["kind"] == "breach_followed"
    assert rows["a.ldn.x"]["evidence"]["metric"] == "Avg_CPU"
    assert rows["b.ldn.x"]["evidence"] is None
    assert rows["b.ldn.x"]["incident_id"] == plain["incident_id"]


def test_the_queue_is_newest_first_and_the_limit_keeps_the_count(client, ops):
    for host in ("a.ldn.x", "b.ldn.x", "c.ldn.x"):
        resolved(client, host)

    body = client.get("/labels/queue?limit=2").json()

    assert body["waiting"] == 3
    assert [row["host"] for row in body["rows"]] == ["c.ldn.x", "b.ldn.x"]


def test_labelling_a_row_takes_it_out_of_the_queue(client, ops):
    verdict = resolved(client, "a.ldn.x")
    row = client.get("/labels/queue").json()["rows"][0]

    assert client.post(f"/verdicts/{row['lead_verdict_id']}/feedback", json={"label": "false_alarm"}).status_code == 200

    assert client.get("/labels/queue").json() == {"waiting": 0, "rows": []}
    assert verdict["incident_id"] == row["incident_id"]


def test_an_incident_over_28_days_old_is_not_asked_about(client, ops, repository):
    verdict = resolved(client, "a.ldn.x")
    incident = repository._incidents[uuid.UUID(verdict["incident_id"])]
    stale = datetime.now(timezone.utc) - timedelta(days=29)
    repository._incidents[incident.id] = incident.model_copy(update={"confirmed_at": stale, "opened_at": stale})

    assert client.get("/labels/queue").json()["waiting"] == 0


def test_reading_the_queue_writes_no_label(client, ops, repository):
    verdict = resolved(client, "a.ldn.x")
    breach(client, "a.ldn.x", since=16.5)

    client.get("/labels/queue")
    client.get("/labels/summary?host=a.ldn.x")
    client.get(f"/incidents/{verdict['incident_id']}")

    # Nothing in the judge writes a label by itself, a false alarm least of all (spec G8).
    assert repository._feedback == {} and repository._history == {}


def test_the_incident_carries_its_evidence(client, ops):
    verdict = resolved(client, "a.ldn.x", observed=16)
    other = resolved(client, "b.ldn.x", observed=16)
    breach(client, "a.ldn.x", since=16.5)

    followed = client.get(f"/incidents/{verdict['incident_id']}").json()
    plain = client.get(f"/incidents/{other['incident_id']}").json()

    assert followed["evidence"]["breach_at"] == iso(16.5)
    assert plain["evidence"] is None


def test_summary_counts_labels_not_inferences(client, ops):
    for host, label, observed in (
        ("a.ldn.x", "real_incident", 16),
        ("a.ldn.x", "false_alarm", 40),
        ("b.ldn.x", "real_incident", 16),
    ):
        verdict = resolved(client, host, observed=observed)
        client.post(f"/verdicts/{verdict['id']}/feedback", json={"label": label})
    resolved(client, "c.ldn.x")
    breach(client, "c.ldn.x", since=16.5)  # a breach followed, and nobody labelled it

    body = client.get("/labels/summary?host=a.ldn.x").json()

    assert (body["labelled"], body["real"], body["false_alarm"], body["suggested"], body["waiting"]) == (3, 2, 1, 0, 1)
    assert body["host"] == {"host": "a.ldn.x", "labels": 2, "needed": 10}
    assert client.get("/labels/summary").json()["host"] is None


def test_summary_since_counts_only_labels_changed_after_it(client, ops):
    first = resolved(client, "a.ldn.x")
    client.post(f"/verdicts/{first['id']}/feedback", json={"label": "real_incident"})
    cut = datetime.now(timezone.utc).isoformat()
    second = resolved(client, "b.ldn.x")
    client.post(f"/verdicts/{second['id']}/feedback", json={"label": "false_alarm"})

    body = client.get("/labels/summary", params={"since": cut}).json()

    assert (body["labelled"], body["false_alarm"]) == (1, 1)
    assert client.get("/labels/summary", params={"since": "2026-01-01T00:00:00"}).status_code == 422


def test_a_suggested_label_with_evidence_is_stored_with_its_basis_and_history(client, ops):
    verdict = resolved(client, "a.ldn.x", observed=16)
    breach(client, "a.ldn.x", since=16.5)

    response = client.post(f"/verdicts/{verdict['id']}/feedback", json={"label": "real_incident", "basis": "suggested"})

    assert response.status_code == 200 and response.json()["basis"] == "suggested"
    assert client.get(f"/verdicts/{verdict['id']}/feedback/history").json()[0]["basis"] == "suggested"
    assert client.get("/labels/summary").json()["suggested"] == 1


def test_suggested_without_evidence_or_with_a_false_alarm_is_refused(client, ops):
    plain = resolved(client, "a.ldn.x", observed=16)
    followed = resolved(client, "b.ldn.x", observed=16)
    breach(client, "b.ldn.x", since=16.5)

    no_evidence = client.post(f"/verdicts/{plain['id']}/feedback", json={"label": "real_incident", "basis": "suggested"})
    false_alarm = client.post(f"/verdicts/{followed['id']}/feedback", json={"label": "false_alarm", "basis": "suggested"})

    assert no_evidence.status_code == 422 and false_alarm.status_code == 422
    for verdict in (plain, followed):
        assert client.get(f"/verdicts/{verdict['id']}/feedback").json()["feedback"] is None


def test_an_incident_flagged_by_an_ungrouped_verdict_cannot_be_suggested(client, ops, repository):
    verdict = client.post(
        "/submit", json={"host": "a.ldn.x", "source_service": "detection", "source_id": "d", "score": 0.9}
    ).json()
    repository._incidents.clear()

    response = client.post(f"/verdicts/{verdict['id']}/feedback", json={"label": "real_incident", "basis": "suggested"})

    assert response.status_code == 422


def test_relabelling_on_your_own_call_replaces_the_basis(client, ops):
    verdict = resolved(client, "a.ldn.x", observed=16)
    breach(client, "a.ldn.x", since=16.5)
    client.post(f"/verdicts/{verdict['id']}/feedback", json={"label": "real_incident", "basis": "suggested"})

    body = client.post(f"/verdicts/{verdict['id']}/feedback", json={"label": "real_incident"}).json()

    assert (body["basis"], body["revision"]) == ("operator", 2)


def test_the_export_is_labelled_incidents_in_the_range_without_who_or_why(client, ops):
    for host, label in (("a.ldn.x", "real_incident"), ("b.ldn.x", "false_alarm")):
        verdict = resolved(client, host, observed=16)
        client.post(f"/verdicts/{verdict['id']}/feedback", json={"label": label, "note": "private"})
    resolved(client, "c.ldn.x")  # unlabelled
    today = datetime.now(timezone.utc).date()

    rows = client.get(f"/labels?from={today - timedelta(days=1)}&to={today + timedelta(days=1)}").json()

    assert [(r["host"], r["label"], r["basis"]) for r in rows] == [
        ("a.ldn.x", "real_incident", "operator"),
        ("b.ldn.x", "false_alarm", "operator"),
    ]
    assert rows[0]["first_observed_at"] == iso(16) and rows[0]["peak_score"] == 0.9
    assert not {"actor_id", "actor_name", "note"} & set(rows[0])
    assert client.get(f"/labels?from={today + timedelta(days=1)}&to={today + timedelta(days=2)}").json() == []


def test_the_export_range_is_checked(client):
    assert client.get("/labels?from=2026-06-02&to=2026-06-01").status_code == 422
    assert client.get("/labels?from=2024-01-01&to=2026-06-01").status_code == 422
