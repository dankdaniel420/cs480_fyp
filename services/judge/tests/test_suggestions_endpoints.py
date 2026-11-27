"""SCRUM-194: GET /policy/suggestions over the in-memory repository."""

import uuid

HOST = "srv-ldn-014"


def _submit(client, host: str, score: float) -> dict:
    response = client.post(
        "/submit",
        json={"host": host, "source_service": "detection", "source_id": f"det-{uuid.uuid4().hex[:8]}", "score": score},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_suggestions_are_computed_from_labelled_verdicts(client, operator, act_as):
    act_as(operator)
    # Current threshold is 0.8. Five reals at 0.92, five falses at 0.82:
    # the highest safe threshold within [0.7, 0.9] is 0.90.
    # Ten separate incidents on one host, each labelled and resolved before the next.
    for score, label in [(0.92, "real_incident")] * 5 + [(0.82, "false_alarm")] * 5:
        verdict = _submit(client, HOST, score)
        assert client.post(f"/verdicts/{verdict['id']}/feedback", json={"label": label}).status_code == 200
        assert client.post(f"/incidents/{verdict['incident_id']}/resolution").status_code == 200

    response = client.get("/policy/suggestions")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["policy_version"] == 1
    assert body["computed_at"]
    assert body["feedback_revision_fingerprint"]

    by_host = {suggestion["host"]: suggestion for suggestion in body["suggestions"]}
    assert HOST in by_host
    suggestion = by_host[HOST]
    assert suggestion["current_threshold"] == 0.8
    assert suggestion["suggested_threshold"] == 0.9
    assert suggestion["labels_used"] == 10
    assert suggestion["real_incident_labels"] == 5
    assert suggestion["false_alarm_labels"] == 5
    assert suggestion["labelled_alerts_before"] == 10
    assert suggestion["labelled_alerts_after"] == 5
    assert suggestion["expected_alert_count_change"] == -5
    assert suggestion["diagnostic"] is None


def test_unlabelled_verdicts_do_not_count(client, operator, act_as):
    act_as(operator)
    for _ in range(10):
        _submit(client, HOST, 0.92)

    body = client.get("/policy/suggestions").json()

    assert body["suggestions"] == []


def test_a_host_override_is_its_current_threshold(client, admin, act_as):
    act_as(admin)
    change = {"confirm_threshold": 0.8, "host_overrides": {HOST: 0.6}, "expected_version": 1, "reason": "quieter host"}
    assert client.put("/policy", json=change).status_code == 200
    verdict = _submit(client, HOST, 0.92)
    client.post(f"/verdicts/{verdict['id']}/feedback", json={"label": "real_incident"})

    body = client.get("/policy/suggestions").json()

    assert body["policy_version"] == 2
    assert body["suggestions"][0]["current_threshold"] == 0.6
