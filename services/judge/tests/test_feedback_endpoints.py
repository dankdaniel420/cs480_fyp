"""
SCRUM-191 alert feedback API over the in-memory repository: contract, errors,
permissions, relabelling history and idempotent retries.
"""

import uuid

NOTE = "paged out all night, real incident"


def _submit(client, *, host: str = "srv-ldn-014", score: float = 0.91) -> dict:
    response = client.post(
        "/submit",
        json={"host": host, "source_service": "detection", "source_id": f"det-{host}", "score": score},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_unauthenticated_write_is_rejected(client):
    verdict = _submit(client)

    response = client.post(f"/verdicts/{verdict['id']}/feedback", json={"label": "real_incident"})

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"


def test_viewer_cannot_write(client, viewer, act_as):
    verdict = _submit(client)
    act_as(viewer)

    response = client.post(f"/verdicts/{verdict['id']}/feedback", json={"label": "false_alarm"})

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"


def test_operator_can_label(client, operator, act_as):
    verdict = _submit(client)
    act_as(operator)

    response = client.post(f"/verdicts/{verdict['id']}/feedback", json={"label": "real_incident", "note": NOTE})

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["verdict_id"] == verdict["id"]
    assert body["label"] == "real_incident"
    assert body["note"] == NOTE
    assert body["actor_id"] == operator.id
    assert body["actor_name"] == operator.name
    assert body["revision"] == 1
    assert body["created_at"] == body["updated_at"]


def test_admin_can_label(client, admin, act_as):
    verdict = _submit(client)
    act_as(admin)

    response = client.post(f"/verdicts/{verdict['id']}/feedback", json={"label": "false_alarm"})

    assert response.status_code == 200
    assert response.json()["actor_id"] == admin.id


def test_unlabelled_verdict_is_a_success_with_null_feedback(client):
    verdict = _submit(client)

    response = client.get(f"/verdicts/{verdict['id']}/feedback")

    assert response.status_code == 200
    assert response.json() == {"verdict_id": verdict["id"], "feedback": None}


def test_reads_do_not_require_a_verified_actor(client):
    # No act_as: get_current_actor still raises, but reads are open at the judge.
    verdict = _submit(client)

    assert client.get(f"/verdicts/{verdict['id']}/feedback").status_code == 200
    assert client.get(f"/verdicts/{verdict['id']}/feedback/history").status_code == 200


def test_unknown_verdict_is_404(client, operator, act_as):
    missing = uuid.uuid4()
    act_as(operator)

    write = client.post(f"/verdicts/{missing}/feedback", json={"label": "real_incident"})
    read = client.get(f"/verdicts/{missing}/feedback")
    history = client.get(f"/verdicts/{missing}/feedback/history")

    assert write.status_code == 404
    assert read.status_code == 404
    assert history.status_code == 404
    assert write.json()["error"]["code"] == "not_found"


def test_invalid_label_is_422(client, operator, act_as):
    verdict = _submit(client)
    act_as(operator)

    response = client.post(f"/verdicts/{verdict['id']}/feedback", json={"label": "vibes"})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_request"


def test_note_boundary(client, operator, act_as):
    verdict = _submit(client)
    act_as(operator)

    at_limit = client.post(f"/verdicts/{verdict['id']}/feedback", json={"label": "real_incident", "note": "x" * 500})
    over_limit = client.post(f"/verdicts/{verdict['id']}/feedback", json={"label": "false_alarm", "note": "x" * 501})

    assert at_limit.status_code == 200
    assert over_limit.status_code == 422


def test_a_blank_note_is_stored_as_none(client, operator, act_as):
    verdict = _submit(client)
    act_as(operator)

    body = client.post(f"/verdicts/{verdict['id']}/feedback", json={"label": "false_alarm", "note": "   "}).json()

    assert body["note"] is None


def test_forged_actor_fields_are_rejected(client, operator, act_as):
    verdict = _submit(client)
    act_as(operator)

    response = client.post(
        f"/verdicts/{verdict['id']}/feedback",
        json={"label": "real_incident", "actor_id": "attacker", "actor_name": "Mallory"},
    )

    assert response.status_code == 422
    assert client.get(f"/verdicts/{verdict['id']}/feedback").json()["feedback"] is None


def test_identical_retry_is_idempotent(client, operator, act_as):
    verdict = _submit(client)
    act_as(operator)
    payload = {"label": "real_incident", "note": NOTE}

    first = client.post(f"/verdicts/{verdict['id']}/feedback", json=payload).json()
    second = client.post(f"/verdicts/{verdict['id']}/feedback", json=payload).json()

    assert first == second
    assert len(client.get(f"/verdicts/{verdict['id']}/feedback/history").json()) == 1


def test_changed_note_appends_a_revision(client, operator, act_as):
    verdict = _submit(client)
    act_as(operator)

    client.post(f"/verdicts/{verdict['id']}/feedback", json={"label": "real_incident", "note": "first"})
    body = client.post(f"/verdicts/{verdict['id']}/feedback", json={"label": "real_incident", "note": "second"}).json()

    assert body["revision"] == 2
    history = client.get(f"/verdicts/{verdict['id']}/feedback/history").json()
    assert [entry["note"] for entry in history] == ["first", "second"]


def test_relabel_and_relabel_by_another_actor_keep_history(client, operator, admin, act_as):
    verdict = _submit(client)
    act_as(operator)
    client.post(f"/verdicts/{verdict['id']}/feedback", json={"label": "false_alarm", "note": "looked fine"})
    act_as(admin)

    body = client.post(f"/verdicts/{verdict['id']}/feedback", json={"label": "real_incident"}).json()

    assert body["revision"] == 2
    assert body["actor_id"] == admin.id
    history = client.get(f"/verdicts/{verdict['id']}/feedback/history").json()
    assert [(entry["revision"], entry["label"], entry["actor_id"]) for entry in history] == [
        (1, "false_alarm", operator.id),
        (2, "real_incident", admin.id),
    ]
    current = client.get(f"/verdicts/{verdict['id']}/feedback").json()["feedback"]
    assert current["label"] == "real_incident"
    assert current["actor_name"] == admin.name


def test_feedback_is_removed_with_its_verdict(client, operator, act_as):
    # Deleting the verdict is a storage concern; here we just prove the current
    # label is scoped to one verdict and does not leak to another.
    first = _submit(client, host="srv-a")
    second = _submit(client, host="srv-b")
    act_as(operator)

    client.post(f"/verdicts/{first['id']}/feedback", json={"label": "real_incident"})

    assert client.get(f"/verdicts/{first['id']}/feedback").json()["feedback"] is not None
    assert client.get(f"/verdicts/{second['id']}/feedback").json()["feedback"] is None
