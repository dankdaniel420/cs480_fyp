"""The handover summary and the notes: GET /handover/summary, GET and POST /handovers (in-memory repository)."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest

DAY = datetime(2026, 5, 30, tzinfo=timezone.utc)


def flag(client, host="srv-ldn-014.ldn.x", score=0.9, **change) -> dict:
    body = {"host": host, "source_service": "detection", "source_id": f"s-{uuid.uuid4().hex[:6]}", "score": score, **change}
    response = client.post("/submit", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def summary(client, **params) -> dict:
    response = client.get("/handover/summary", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def hand_over(client, note="quiet night"):
    return client.post("/handovers", json={"note": note})


def window() -> str:
    today = datetime.now(timezone.utc).date()
    return f"from={today - timedelta(days=1)}&to={today + timedelta(days=1)}"


def test_the_summary_counts_what_the_report_counts_for_the_same_incidents(client, act_as, operator):
    act_as(operator)
    real, other = flag(client, "a.ldn.x"), flag(client, "b.ldn.x")
    flag(client, "c.ldn.x", score=0.5)  # inconclusive
    client.post(f"/verdicts/{real['id']}/acknowledgement", json={})
    client.post(f"/verdicts/{real['id']}/feedback", json={"label": "real_incident"})
    client.post(f"/incidents/{other['incident_id']}/resolution")

    totals = summary(client)["totals"]

    assert totals == client.get(f"/analytics/response?{window()}").json()["totals"]
    assert (totals["confirmed"], totals["unconfirmed"], totals["acknowledged"], totals["resolved_manual"]) == (2, 1, 1, 1)


def test_the_default_window_is_12_hours_without_a_handover_and_the_last_one_after(client, act_as, operator):
    before = datetime.now(timezone.utc)
    since = datetime.fromisoformat(summary(client)["since"])
    assert before - timedelta(hours=12, seconds=5) <= since <= before - timedelta(hours=11, minutes=59)

    act_as(operator)
    handed = hand_over(client).json()

    assert summary(client)["since"] == handed["created_at"]


def test_open_rows_hold_every_open_real_incident_with_owner_and_newest_comment_and_exclude_simulated(client, act_as, operator):
    act_as(operator)
    owned, plain = flag(client, "a.ldn.x"), flag(client, "b.ldn.x")
    flag(client, "c.ldn.x", score=0.5)
    flag(client, "sim.ldn.x", source_id="blob-inject-1")
    client.post(f"/verdicts/{owned['id']}/acknowledgement", json={})
    client.post(f"/incidents/{owned['incident_id']}/comments", json={"text": "first"})
    client.post(f"/incidents/{owned['incident_id']}/comments", json={"text": "second"})
    client.put(f"/incidents/{plain['incident_id']}/snooze", json={"hours": 1, "reason": "noisy"})

    body = summary(client)

    assert [r["host"] for r in body["open"]] == ["b.ldn.x", "a.ldn.x", "c.ldn.x"]  # unowned first, inconclusive last
    rows = {r["host"]: r for r in body["open"]}
    assert (rows["a.ldn.x"]["owner_name"], rows["a.ldn.x"]["last_comment"], rows["a.ldn.x"]["last_comment_by"]) == (
        "Olive Ops",
        "second",
        "Olive Ops",
    )
    assert rows["b.ldn.x"]["owner_name"] is None and rows["b.ldn.x"]["snooze"]["reason"] == "noisy"
    assert [s["host"] for s in body["snoozed"]] == ["b.ldn.x"]


def test_resolved_rows_carry_the_label_and_never_infer_one(client, act_as, operator):
    act_as(operator)
    labelled, unlabelled = flag(client, "a.ldn.x"), flag(client, "b.ldn.x")
    client.post(f"/verdicts/{labelled['id']}/feedback", json={"label": "false_alarm"})
    for made in (labelled, unlabelled):
        client.post(f"/incidents/{made['incident_id']}/resolution")

    rows = {r["host"]: r for r in summary(client)["resolved"]}

    assert rows["a.ldn.x"]["label"] == "false_alarm" and rows["a.ldn.x"]["resolution"] == "manual"
    assert rows["a.ldn.x"]["resolved_by_name"] == "Olive Ops"
    assert rows["b.ldn.x"]["label"] is None


def test_a_breach_that_followed_does_not_label_an_unlabelled_incident(client, act_as, operator):
    def iso(hours: float) -> str:
        return (DAY + timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")

    act_as(operator)
    made = flag(client, "a.ldn.x", observed_at=iso(16))
    client.post(f"/incidents/{made['incident_id']}/resolution")
    forecast = {
        "source_id": "b-1",
        "origin": iso(16.25),
        "horizon_h": 4,
        "flag_score": 0.5,
        "hosts": [
            {
                "host": "a.ldn.x",
                "will_breach": True,
                "breach_score": 0.95,
                "breaching_metrics": ["Avg_CPU"],
                "metrics": [
                    {
                        "metric": "Avg_CPU",
                        "threshold": 80.0,
                        "breach": {"1h": 0.95, "4h": 0.95, "12h": 0.95},
                        "breached_since": iso(16.5),
                        "forecast": [{"time": iso(17), "p10": 85.0, "p50": 90.0, "p90": 95.0}],
                    }
                ],
            }
        ],
    }
    assert client.post("/forecasts", json=forecast).status_code == 201

    (row,) = summary(client)["resolved"]

    assert row["label"] is None


@pytest.mark.parametrize("offset", [timedelta(minutes=5), -timedelta(days=7, minutes=1)])
def test_since_in_the_future_or_over_7_days_back_is_422(client, offset):
    since = (datetime.now(timezone.utc) + offset).isoformat()
    assert client.get("/handover/summary", params={"since": since}).status_code == 422


def test_an_explicit_since_narrows_the_window_and_a_naive_one_is_utc(client, act_as, operator):
    act_as(operator)
    made = flag(client)
    client.post(f"/incidents/{made['incident_id']}/resolution")
    naive = (datetime.now(timezone.utc) - timedelta(hours=2)).replace(tzinfo=None)

    assert summary(client, since=(datetime.now(timezone.utc) - timedelta(hours=2)).isoformat())["totals"]["confirmed"] == 1
    assert len(summary(client, since=naive.isoformat())["resolved"]) == 1


def test_a_handover_is_201_stores_the_note_and_the_actor_from_the_token_and_lists_first(client, act_as, operator, admin):
    act_as(operator)
    flag(client)
    first = hand_over(client, "  two open, host 14 is the one  ")
    act_as(admin)
    second = hand_over(client, "all quiet")

    assert first.status_code == 201
    body = first.json()
    uuid.UUID(body["id"])
    assert (body["note"], body["by_name"], body["by_id"]) == ("two open, host 14 is the one", "Olive Ops", "u-ops-1")
    assert body["since"] == body["summary"]["since"] and len(body["summary"]["open"]) == 1
    listed = client.get("/handovers").json()
    assert [h["id"] for h in listed] == [second.json()["id"], body["id"]]
    assert client.get("/handovers?limit=1").json()[0]["by_name"] == "Ada Admin"


def test_a_handover_keeps_the_summary_its_author_saw_after_a_later_label(client, act_as, operator):
    act_as(operator)
    made = flag(client)
    stored = hand_over(client).json()

    client.post(f"/verdicts/{made['id']}/feedback", json={"label": "real_incident"})

    kept = client.get("/handovers").json()[0]
    assert kept == stored and kept["summary"]["totals"]["labelled"] == 0


def test_a_handover_changes_no_incident(client, act_as, operator):
    act_as(operator)
    made = flag(client)
    hand_over(client)
    assert client.get(f"/incidents/{made['incident_id']}").json()["incident"]["status"] == "open"


def test_a_handover_needs_a_token_the_permission_and_a_note_of_1_to_2000_characters(client, act_as, viewer, operator):
    assert hand_over(client).status_code == 401
    act_as(viewer)
    assert hand_over(client).status_code == 403
    assert client.get("/handovers").json() == []
    act_as(operator)
    for body in ({"note": ""}, {"note": "   "}, {"note": "x" * 2001}, {}, {"note": "hi", "by_name": "Eve"}):
        assert client.post("/handovers", json=body).status_code == 422
    assert client.post("/handovers", json={"note": "x" * 2000}).status_code == 201


def test_the_reads_need_no_token(client):
    assert client.get("/handover/summary").status_code == 200
    assert client.get("/handovers").status_code == 200
    assert client.get("/handovers?limit=0").status_code == 422
    assert client.get("/handovers?limit=51").status_code == 422
