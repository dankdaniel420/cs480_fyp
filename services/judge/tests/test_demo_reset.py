"""Demo reset hides what an injection caused and keeps the rows; real rows are never touched."""

import uuid

REAL = {"host": "srv-real-1", "source_service": "prediction", "source_id": "pred-1", "score": 0.9}
INJECTED = {"host": "srv-sim-1", "source_service": "detection", "source_id": "blob-inject-1", "score": 0.95}


def _submit(client, flag) -> dict:
    response = client.post("/submit", json=flag)
    assert response.status_code == 201, response.text
    return response.json()


def run_reset_scenario(client) -> None:
    """Shared by the in-memory and the Postgres tests: the same contract on both."""
    real = [_submit(client, REAL), _submit(client, REAL)]
    sim = [_submit(client, INJECTED), _submit(client, INJECTED)]
    assert all(v["simulated"] for v in sim) and not any(v["simulated"] for v in real)
    real_before = (
        client.get("/verdicts", params={"simulated": False}).json(),
        client.get("/incidents", params={"simulated": False}).json(),
    )
    sim_incident = sim[0]["incident_id"]

    response = client.post("/demo/reset")

    assert response.status_code == 200
    body = response.json()
    assert (body["hidden_verdicts"], body["hidden_incidents"]) == (2, 1)
    assert sorted(body["verdict_ids"]) == sorted(v["id"] for v in sim)

    # Real rows: identical, field for field.
    assert (
        client.get("/verdicts", params={"simulated": False}).json(),
        client.get("/incidents", params={"simulated": False}).json(),
    ) == real_before
    assert [v["id"] for v in client.get("/verdicts").json()] == [v["id"] for v in reversed(real)]
    assert [i["host"] for i in client.get("/incidents").json()] == ["srv-real-1"]
    assert client.get("/verdicts", params={"simulated": True}).json() == []
    assert client.get("/incidents", params={"status": "open", "simulated": True}).json() == []
    assert (
        client.get("/verdicts", params={"after": f"{real[0]['created_at']},{real[0]['id']}"}).json()[0]["id"] == real[1]["id"]
    )

    # By id: 404, unless asked for.
    assert client.get(f"/verdicts/{sim[0]['id']}").status_code == 404
    assert client.get(f"/incidents/{sim_incident}").status_code == 404
    assert client.get(f"/verdicts/{sim[0]['id']}/feedback").status_code == 404
    assert client.get(f"/verdicts/{real[0]['id']}").status_code == 200

    # include_reset shows them, marked, with the open incident resolved by the reset.
    shown = client.get("/verdicts", params={"include_reset": True}).json()
    assert len(shown) == 4
    assert {v["id"] for v in shown if v["reset_at"]} == {v["id"] for v in sim}
    incident = client.get(f"/incidents/{sim_incident}", params={"include_reset": True}).json()
    assert incident["incident"]["reset_at"] and incident["incident"]["status"] == "resolved"
    assert incident["incident"]["resolution"] == "manual" and incident["incident"]["resolved_by_name"] == "Demo reset"
    assert incident["incident"]["resolved_at"]
    assert [v["id"] for v in incident["verdicts"]] == [v["id"] for v in sim]
    assert client.get(f"/verdicts/{sim[0]['id']}", params={"include_reset": True}).status_code == 200
    assert len(client.get("/incidents", params={"include_reset": True}).json()) == 2

    # Idempotent.
    assert client.post("/demo/reset").json() == {"hidden_verdicts": 0, "hidden_incidents": 0, "verdict_ids": []}

    # A new injected flag opens a fresh incident, visible by default.
    again = _submit(client, INJECTED)
    assert again["incident_event"] == "opened" and again["incident_id"] != sim_incident
    assert [i["id"] for i in client.get("/incidents", params={"simulated": True}).json()] == [again["incident_id"]]
    assert client.post("/demo/reset").json()["verdict_ids"] == [again["id"]]


def test_reset_hides_simulated_rows_and_keeps_real_ones(client):
    run_reset_scenario(client)


def test_a_reset_verdict_cannot_be_acknowledged(client, act_as, operator):
    sim = _submit(client, INJECTED)
    client.post("/demo/reset")
    act_as(operator)

    assert client.post(f"/verdicts/{sim['id']}/acknowledgement").status_code == 404
    assert client.delete(f"/verdicts/{sim['id']}/acknowledgement").status_code == 404
    assert client.post(f"/incidents/{sim['incident_id']}/resolution").status_code == 404


def test_reset_with_nothing_simulated_changes_nothing(client):
    _submit(client, REAL)

    assert client.post("/demo/reset").json() == {"hidden_verdicts": 0, "hidden_incidents": 0, "verdict_ids": []}
    assert len(client.get("/verdicts").json()) == 1


def test_reset_keeps_an_already_resolved_simulated_incident_resolution(client, repository):
    sim = _submit(client, INJECTED)
    incident = repository._incidents[uuid.UUID(sim["incident_id"])]
    resolved = incident.model_copy(update={"status": "resolved", "resolution": "quiet", "resolved_at": incident.last_flag_at})
    repository._incidents[incident.id] = resolved

    assert client.post("/demo/reset").json()["hidden_incidents"] == 1
    assert repository._incidents[incident.id].resolution == "quiet"
