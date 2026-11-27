import uuid

import pytest

SUBMISSION = {
    "host": "srv-ldn-014",
    "source_service": "detection",
    "source_id": "det-9001",
    "score": 0.91,
}


def test_health_and_readiness(client):
    assert client.get("/health").json()["status"] == "ok"
    assert client.get("/health/ready").json()["status"] == "ready"


def test_submit_returns_a_verdict(client):
    response = client.post("/submit", json=SUBMISSION)

    assert response.status_code == 201
    body = response.json()
    assert body["host"] == "srv-ldn-014"
    assert body["verdict"] == "confirmed"
    assert body["source_id"] == "det-9001"
    assert body["confidence"] == 0.91
    assert body["reason"]
    uuid.UUID(body["id"])


def test_submitted_verdicts_are_stored(client, repository):
    created = client.post("/submit", json=SUBMISSION).json()

    assert [str(result.id) for result in repository.list(10)] == [created["id"]]


def test_verdicts_are_newest_first_and_limited(client):
    for i in range(3):
        client.post("/submit", json={**SUBMISSION, "source_id": f"det-{i}"})

    assert [v["source_id"] for v in client.get("/verdicts").json()] == ["det-2", "det-1", "det-0"]
    assert [v["source_id"] for v in client.get("/verdicts?limit=2").json()] == ["det-2", "det-1"]
    assert client.get("/verdicts?limit=0").status_code == 422


def test_get_one_verdict(client):
    created = client.post("/submit", json=SUBMISSION).json()

    assert client.get(f"/verdicts/{created['id']}").json() == created
    assert client.get(f"/verdicts/{uuid.uuid4()}").status_code == 404


def test_failures_share_one_error_shape(client):
    missing = client.get(f"/verdicts/{uuid.uuid4()}").json()
    assert missing["error"]["code"] == "not_found"
    assert missing["error"]["request_id"]

    invalid = client.post("/submit", json={**SUBMISSION, "score": 1.4}).json()
    assert invalid["error"]["code"] == "invalid_request"
    assert "score" in invalid["error"]["message"]


def test_bad_submissions_are_rejected(client):
    assert client.post("/submit", json={**SUBMISSION, "score": 1.4}).status_code == 422
    assert client.post("/submit", json={**SUBMISSION, "source_service": "vibes"}).status_code == 422
    assert client.post("/submit", json={**SUBMISSION, "host": ""}).status_code == 422


def test_forecasting_is_a_source(client):
    verdict = client.post("/submit", json={**SUBMISSION, "source_service": "forecasting"}).json()
    assert verdict["source_service"] == "forecasting"


def test_responses_carry_a_request_id(client):
    response = client.get("/health", headers={"X-Request-ID": "abc-123"})

    assert response.headers["X-Request-ID"] == "abc-123"


def test_after_a_cursor_only_newer_verdicts_come_back_oldest_first(client):
    flag = {"host": "srv-1", "source_service": "detection", "source_id": "det-1", "score": 0.9}
    first, second, third = (client.post("/submit", json={**flag, "source_id": f"det-{i}"}).json() for i in range(3))

    since_first = client.get("/verdicts", params={"after": f"{first['created_at']},{first['id']}"}).json()
    one_page = client.get("/verdicts", params={"after": f"{first['created_at']},{first['id']}", "limit": 1}).json()
    caught_up = client.get("/verdicts", params={"after": f"{third['created_at']},{third['id']}"}).json()

    assert [v["id"] for v in since_first] == [second["id"], third["id"]]
    assert [v["id"] for v in one_page] == [second["id"]]
    assert caught_up == []


@pytest.mark.parametrize(
    "after",
    [
        "yesterday",
        "2026-10-03T09:00:00+00:00",
        "2026-10-03T09:00:00+00:00,not-a-uuid",
        "2026-10-03T09:00:00,8f7c2a52-3f0e-4c55-9a6b-0f1d2b3c4d5e",
    ],
    ids=["no id", "no comma", "bad id", "no timezone"],
)
def test_a_malformed_cursor_is_a_422(client, after):
    response = client.get("/verdicts", params={"after": after})

    assert response.status_code == 422 and response.json()["error"]["message"].startswith("after:")


def test_the_data_time_a_flag_was_about_is_stored_and_returned(client):
    created = client.post("/submit", json={**SUBMISSION, "observed_at": "2026-05-28T22:45:00Z"}).json()

    assert created["observed_at"] == "2026-05-28T22:45:00Z"
    assert client.get(f"/verdicts/{created['id']}").json()["observed_at"] == "2026-05-28T22:45:00Z"
    # Older model services send none.
    assert client.post("/submit", json=SUBMISSION).json()["observed_at"] is None
    # A time with no zone can't be placed on the data's clock.
    assert client.post("/submit", json={**SUBMISSION, "observed_at": "2026-05-28T22:45:00"}).status_code == 422
