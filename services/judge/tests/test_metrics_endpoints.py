"""SCRUM-196: GET /metrics/alerts over the in-memory repository."""

import uuid
from datetime import datetime, timedelta, timezone


def _submit(client, host: str, score: float) -> dict:
    response = client.post(
        "/submit",
        json={"host": host, "source_service": "detection", "source_id": f"det-{uuid.uuid4().hex[:8]}", "score": score},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_metrics_count_confirmed_alerts_only(client, operator, act_as):
    act_as(operator)
    today = datetime.now(timezone.utc).date()
    tomorrow = today + timedelta(days=1)

    real = _submit(client, "srv-a", 0.9)
    false = _submit(client, "srv-b", 0.95)
    _submit(client, "srv-c", 0.5)  # inconclusive: not an alert
    assert client.post(f"/verdicts/{real['id']}/feedback", json={"label": "real_incident"}).status_code == 200
    assert client.post(f"/verdicts/{false['id']}/feedback", json={"label": "false_alarm"}).status_code == 200

    response = client.get(f"/metrics/alerts?from={today}&to={tomorrow}")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["host"] is None
    assert body["from_date"] == today.isoformat()
    assert body["to_date"] == tomorrow.isoformat()
    day = body["days"][0]
    assert day["alerts"] == 2
    assert day["labelled_real"] == 1
    assert day["labelled_false"] == 1
    assert day["false_alarm_rate"] == 0.5


def test_invalid_range_is_422(client):
    today = datetime.now(timezone.utc).date()

    response = client.get(f"/metrics/alerts?from={today}&to={today}")

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_request"


def test_unlabelled_alerts_have_null_rate(client, operator, act_as):
    act_as(operator)
    today = datetime.now(timezone.utc).date()
    tomorrow = today + timedelta(days=1)

    _submit(client, "srv-b", 0.9)

    body = client.get(f"/metrics/alerts?from={today}&to={tomorrow}").json()
    assert body["days"][0]["alerts"] == 1
    assert body["days"][0]["false_alarm_rate"] is None


def test_repeats_of_one_incident_are_one_alert(client):
    today = datetime.now(timezone.utc).date()
    for score in (0.9, 0.92, 0.95):
        _submit(client, "srv-a", score)

    day = client.get(f"/metrics/alerts?from={today}&to={today + timedelta(days=1)}").json()["days"][0]

    assert day["alerts"] == 1
