"""
Acknowledging a verdict: a person takes ownership. The first acknowledgement
wins, the actor comes only from the verified token, and un-acknowledging
reopens the verdict.
"""

import uuid

import pytest
from conftest import as_user, gateway_token

FLAG = {"host": "srv-ldn-014", "source_service": "detection", "source_id": "det-1", "score": 0.9}


@pytest.fixture
def verdict(client) -> dict:
    return client.post("/submit", json=FLAG).json()


def test_a_new_verdict_is_open(verdict):
    assert verdict["acknowledgement"] is None


def test_an_operator_acknowledges_and_is_stamped_from_the_token(client, act_as, operator, verdict):
    act_as(operator)

    response = client.post(f"/verdicts/{verdict['id']}/acknowledgement", json={"note": "  on it  "})

    assert response.status_code == 200
    ack = response.json()["acknowledgement"]
    assert (ack["by"], ack["by_name"], ack["note"]) == (operator.id, operator.name, "on it")
    assert client.get(f"/verdicts/{verdict['id']}").json()["acknowledgement"] == ack


def test_the_note_is_optional(client, act_as, operator, verdict):
    act_as(operator)

    response = client.post(f"/verdicts/{verdict['id']}/acknowledgement")

    assert response.status_code == 200 and response.json()["acknowledgement"]["note"] is None


def test_acknowledging_again_is_a_safe_retry_for_the_same_user(client, act_as, operator, verdict):
    act_as(operator)
    first = client.post(f"/verdicts/{verdict['id']}/acknowledgement", json={"note": "on it"}).json()

    again = client.post(f"/verdicts/{verdict['id']}/acknowledgement", json={"note": "different"})

    assert again.status_code == 200 and again.json() == first


def test_someone_else_cannot_take_an_acknowledged_verdict(client, act_as, operator, admin, verdict):
    act_as(operator)
    client.post(f"/verdicts/{verdict['id']}/acknowledgement")

    act_as(admin)
    response = client.post(f"/verdicts/{verdict['id']}/acknowledgement")

    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "conflict" and error["message"].startswith("Already acknowledged by Olive Ops at ")
    assert error["current"]["acknowledgement"]["by"] == operator.id


def test_un_acknowledging_reopens_the_verdict_for_anyone(client, act_as, operator, admin, verdict):
    act_as(operator)
    client.post(f"/verdicts/{verdict['id']}/acknowledgement")

    act_as(admin)
    reopened = client.delete(f"/verdicts/{verdict['id']}/acknowledgement")
    retaken = client.post(f"/verdicts/{verdict['id']}/acknowledgement")

    assert reopened.status_code == 200 and reopened.json()["acknowledgement"] is None
    assert retaken.json()["acknowledgement"]["by"] == admin.id


@pytest.mark.parametrize("method", ["post", "delete"])
def test_an_unknown_verdict_is_a_404(client, act_as, operator, method):
    act_as(operator)

    response = getattr(client, method)(f"/verdicts/{uuid.uuid4()}/acknowledgement")

    assert response.status_code == 404 and response.json()["error"]["code"] == "not_found"


def test_verdicts_list_by_state(client, act_as, operator):
    # Three hosts: verdicts of one host share an incident, and its acknowledgement.
    first, second, third = (client.post("/submit", json={**FLAG, "host": f"srv-{i}"}).json() for i in range(3))
    act_as(operator)
    client.post(f"/verdicts/{second['id']}/acknowledgement")

    open_ids = [v["id"] for v in client.get("/verdicts", params={"state": "open"}).json()]
    acked_ids = [v["id"] for v in client.get("/verdicts", params={"state": "acknowledged"}).json()]

    assert open_ids == [third["id"], first["id"]] and acked_ids == [second["id"]]
    assert len(client.get("/verdicts").json()) == 3
    assert client.get("/verdicts", params={"state": "resolved"}).status_code == 422


@pytest.mark.parametrize(
    "body",
    [{"note": "x" * 501}, {"note": "fine", "by": "attacker"}],
    ids=["note over 500 characters", "a forged actor field"],
)
def test_a_bad_body_is_refused(client, act_as, operator, verdict, body):
    act_as(operator)

    assert client.post(f"/verdicts/{verdict['id']}/acknowledgement", json=body).status_code == 422


def test_a_viewer_cannot_acknowledge(client, act_as, viewer, verdict):
    act_as(viewer)

    response = client.post(f"/verdicts/{verdict['id']}/acknowledgement")

    assert response.status_code == 403 and response.json()["error"]["code"] == "forbidden"


def test_a_real_operator_token_acknowledges_end_to_end(client, verdict):
    token = gateway_token(name="Olive Ops")

    response = client.post(f"/verdicts/{verdict['id']}/acknowledgement", headers=as_user(token))

    assert response.status_code == 200 and response.json()["acknowledgement"]["by_name"] == "Olive Ops"
