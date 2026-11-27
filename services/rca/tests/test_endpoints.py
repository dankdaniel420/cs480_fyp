"""The service must answer the same way whether or not the LLM is available."""

import uuid


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_ready(client):
    assert client.get("/health/ready").json() == {"status": "ready"}


def test_investigate_returns_an_rca(client, alert):
    response = client.post("/investigate", json=alert.model_dump(mode="json"))
    assert response.status_code == 201
    body = response.json()
    assert body["alert_id"] == alert.alert_id
    assert body["host"] == alert.host
    assert body["source"] in {"llm", "template"}
    assert body["summary"]


def test_same_alert_is_not_investigated_twice(client, alert):
    """Detection and prediction can flag the same thing. Only investigate once."""
    first = client.post("/investigate", json=alert.model_dump(mode="json")).json()
    second = client.post("/investigate", json=alert.model_dump(mode="json")).json()
    assert first["id"] == second["id"]


def test_list_and_get(client, alert):
    created = client.post("/investigate", json=alert.model_dump(mode="json")).json()
    assert len(client.get("/rca").json()) == 1
    assert client.get(f"/rca/{created['id']}").json()["id"] == created["id"]


def test_unknown_rca_is_404_with_the_shared_error_shape(client):
    response = client.get(f"/rca/{uuid.uuid4()}")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_bad_alert_is_rejected(client):
    response = client.post("/investigate", json={"host": "x"})
    assert response.status_code == 422
