"""Incidents over the API: repeats group, ownership and labels span them, and they close."""

import uuid
from datetime import timedelta

FLAG = {"host": "srv-ldn-014", "source_service": "prediction", "source_id": "pred-1", "score": 0.9}


def _submit(client, **change) -> dict:
    response = client.post("/submit", json={**FLAG, **change})
    assert response.status_code == 201, response.text
    return response.json()


def _age(repository, incident_id: str) -> None:
    """Push an incident's last flag past the quiet period, rather than waiting it out."""
    incident = repository._incidents[uuid.UUID(incident_id)]
    repository._incidents[incident.id] = incident.model_copy(
        update={"last_flag_at": incident.last_flag_at - timedelta(hours=1)}
    )


def test_repeat_flags_for_a_host_are_one_incident(client):
    first, second, third = _submit(client), _submit(client), _submit(client, host="srv-ldn-015")

    assert [first["incident_event"], second["incident_event"], third["incident_event"]] == ["opened", "repeat", "opened"]
    assert first["incident_id"] == second["incident_id"] != third["incident_id"]
    incidents = client.get("/incidents").json()
    assert [(i["host"], i["flag_count"]) for i in incidents] == [("srv-ldn-015", 1), ("srv-ldn-014", 2)]


def test_an_incident_lists_its_verdicts_oldest_first(client):
    first, second = _submit(client), _submit(client, source_service="detection")

    detail = client.get(f"/incidents/{first['incident_id']}").json()

    assert [v["id"] for v in detail["verdicts"]] == [first["id"], second["id"]]
    assert detail["incident"]["sources"] == ["prediction", "detection"]
    assert client.get("/incidents/00000000-0000-0000-0000-000000000000").status_code == 404


def test_acknowledging_one_verdict_owns_the_whole_incident_and_what_follows(client, act_as, operator):
    first, second = _submit(client), _submit(client)
    act_as(operator)

    client.post(f"/verdicts/{first['id']}/acknowledgement", json={"note": "on it"})
    later = _submit(client)

    assert client.get(f"/verdicts/{second['id']}").json()["acknowledgement"]["by_name"] == operator.name
    assert later["acknowledgement"]["note"] == "on it"
    assert client.get(f"/incidents/{first['incident_id']}").json()["incident"]["acknowledgement"]["by"] == operator.id

    client.delete(f"/verdicts/{later['id']}/acknowledgement")
    assert client.get(f"/verdicts/{first['id']}").json()["acknowledgement"] is None


def test_a_label_covers_every_verdict_of_the_incident(client, act_as, operator):
    first, second = _submit(client), _submit(client)
    act_as(operator)

    client.post(f"/verdicts/{second['id']}/feedback", json={"label": "real_incident", "note": "leak"})
    escalation = _submit(client, source_service="detection")

    assert escalation["incident_event"] == "escalated"
    for verdict in (first, second, escalation):
        feedback = client.get(f"/verdicts/{verdict['id']}/feedback").json()["feedback"]
        assert (feedback["label"], feedback["note"]) == ("real_incident", "leak")
    client.post(f"/verdicts/{escalation['id']}/feedback", json={"label": "false_alarm"})
    history = client.get(f"/verdicts/{first['id']}/feedback/history").json()
    assert [(h["revision"], h["label"]) for h in history] == [(1, "real_incident"), (2, "false_alarm")]


def test_a_labelled_incident_counts_once_towards_suggestions(client, act_as, operator):
    verdicts = [_submit(client) for _ in range(12)]
    act_as(operator)

    client.post(f"/verdicts/{verdicts[-1]['id']}/feedback", json={"label": "false_alarm"})

    suggestion = client.get("/policy/suggestions").json()["suggestions"][0]
    assert suggestion["false_alarm_labels"] == 1
    assert suggestion["suggested_threshold"] is None


def test_a_resolved_incident_is_not_reopened_by_the_next_flag(client, act_as, operator):
    first = _submit(client)
    act_as(operator)

    resolved = client.post(f"/incidents/{first['incident_id']}/resolution").json()
    again = client.post(f"/incidents/{first['incident_id']}/resolution").json()
    after = _submit(client)

    assert (resolved["status"], resolved["resolution"], resolved["resolved_by_name"]) == ("resolved", "manual", operator.name)
    assert again["resolved_at"] == resolved["resolved_at"]  # resolving twice changes nothing
    assert after["incident_event"] == "opened" and after["incident_id"] != first["incident_id"]
    assert client.post("/incidents/00000000-0000-0000-0000-000000000000/resolution").status_code == 404


def test_resolving_needs_the_acknowledge_permission(client, act_as, viewer):
    first = _submit(client)
    assert client.post(f"/incidents/{first['incident_id']}/resolution").status_code == 401
    act_as(viewer)
    assert client.post(f"/incidents/{first['incident_id']}/resolution").status_code == 403


def test_a_quiet_incident_closes_and_the_next_flag_opens_another(client, repository):
    first = _submit(client)
    _age(repository, first["incident_id"])

    listed = client.get("/incidents", params={"status": "resolved"}).json()
    after = _submit(client)

    assert [i["resolution"] for i in listed] == ["quiet"]
    assert after["incident_event"] == "opened"
    assert [i["status"] for i in client.get("/incidents", params={"status": "open"}).json()] == ["open"]


def test_a_quiet_incident_is_closed_by_the_next_flag_even_unread(client, repository):
    first = _submit(client)
    _age(repository, first["incident_id"])

    assert _submit(client)["incident_event"] == "opened"


def test_simulated_comes_from_the_source_id_not_the_client(client):
    real = _submit(client, source_id="20261108T101500Z/batch-1.csv")
    injected = _submit(client, source_id="20261108T101500Z/inject-3f2a.csv:srv-ldn-014")
    forged = _submit(client, host="srv-ldn-015", simulated=True)

    assert [real["simulated"], injected["simulated"], forged["simulated"]] == [False, True, False]


def test_simulated_flags_never_merge_into_a_real_incident(client):
    real, injected = _submit(client), _submit(client, source_id="inject-1")
    real_again, injected_again = _submit(client), _submit(client, source_id="inject-2")

    assert real["incident_id"] == real_again["incident_id"] != injected["incident_id"] == injected_again["incident_id"]
    assert [real["incident_event"], injected["incident_event"]] == ["opened", "opened"]
    assert [real_again["incident_event"], injected_again["incident_event"]] == ["repeat", "repeat"]
    assert {i["id"]: i["simulated"] for i in client.get("/incidents").json()} == {
        real["incident_id"]: False,
        injected["incident_id"]: True,
    }


def test_lists_filter_on_simulated(client):
    real, injected = _submit(client), _submit(client, source_id="inject-1")

    def ids(path: str, simulated: str | None) -> list[str]:
        return [x["id"] for x in client.get(path, params={"simulated": simulated} if simulated else {}).json()]

    assert ids("/verdicts", "true") == [injected["id"]]
    assert ids("/verdicts", "false") == [real["id"]]
    assert len(ids("/verdicts", None)) == 2
    assert ids("/incidents", "true") == [injected["incident_id"]]
    assert ids("/incidents", "false") == [real["incident_id"]]
    assert len(ids("/incidents", None)) == 2


def test_labels_on_simulated_incidents_never_tune_thresholds(client, repository, act_as, operator):
    real = _submit(client)
    injected = _submit(client, source_id="20261108T101500Z/inject-ab12.csv:srv-ldn-014")
    act_as(operator)
    for verdict in (real, injected):
        client.post(f"/verdicts/{verdict['id']}/feedback", json={"label": "false_alarm"})

    assert [e.verdict_id for e in repository.feedback_evidence()] == [uuid.UUID(real["id"])]
    assert len(repository.alert_evidence()) == 1


def test_an_incident_spans_the_data_times_of_its_flags(client):
    first = _submit(client, observed_at="2026-05-28T22:45:00Z")
    _submit(client, observed_at="2026-05-28T22:15:00Z")
    _submit(client)  # from a model service that sends none
    _submit(client, observed_at="2026-05-29T01:00:00Z")

    incident = client.get(f"/incidents/{first['incident_id']}").json()["incident"]

    assert (incident["first_observed_at"], incident["last_observed_at"]) == ("2026-05-28T22:15:00Z", "2026-05-29T01:00:00Z")
    older = _submit(client, host="srv-ldn-015")
    assert client.get(f"/incidents/{older['incident_id']}").json()["incident"]["first_observed_at"] is None
