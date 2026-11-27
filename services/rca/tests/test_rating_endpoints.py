"""Operators rate an RCA right or wrong (spec rca-feedback R1-R9; HLD rca-feedback §4, §6)."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from conftest import as_user, stored_rca, token

OPERATOR = as_user(token())
VIEWER = as_user(token(perms=("monitoring:read",)))


def rate(client, rca_id, headers=OPERATOR, **body):
    return client.put(f"/rca/{rca_id}/rating", json=body, headers=headers)


# ----- R1-R3: one click saves; changes are revisions ---------------------


def test_one_click_saves_a_rating_as_revision_1(client, repository, alert, evidence):
    rca = stored_rca(repository, alert, evidence, "det-1")

    response = rate(client, rca.id, rating="right")

    assert response.status_code == 200
    body = response.json()
    assert body["rca_id"] == str(rca.id)
    assert (body["rating"], body["correct_cause"], body["note"]) == ("right", None, None)
    assert (body["actor_id"], body["actor_name"], body["revision"]) == ("op-1", "Olive Operator", 1)
    assert client.get(f"/rca/{rca.id}/rating").json() == {"rca_id": str(rca.id), "rating": body}


def test_wrong_then_the_correct_cause_is_revision_2(client, repository, alert, evidence):
    rca = stored_rca(repository, alert, evidence, "det-1")  # cpu_saturation

    rate(client, rca.id, rating="wrong")
    response = rate(client, rca.id, rating="wrong", correct_cause="disk_io", note="  Queue spiked, CPU was a symptom ")

    body = response.json()
    assert (body["rating"], body["correct_cause"], body["revision"]) == ("wrong", "disk_io", 2)
    assert body["note"] == "Queue spiked, CPU was a symptom"


def test_an_identical_rating_changes_nothing(client, repository, alert, evidence):
    rca = stored_rca(repository, alert, evidence, "det-1")
    first = rate(client, rca.id, rating="right").json()

    again = rate(client, rca.id, rating="right").json()

    assert again == first


def test_another_operator_rating_the_same_way_is_a_new_revision(client, repository, alert, evidence):
    rca = stored_rca(repository, alert, evidence, "det-1")
    rate(client, rca.id, rating="right")

    body = rate(client, rca.id, headers=as_user(token(sub="op-2", name="Otto")), rating="right").json()

    assert (body["actor_name"], body["revision"]) == ("Otto", 2)


def test_a_blank_note_is_stored_as_none(client, repository, alert, evidence):
    rca = stored_rca(repository, alert, evidence, "det-1")
    assert rate(client, rca.id, rating="wrong", note="   ").json()["note"] is None


def test_an_unrated_rca_reads_as_none(client, repository, alert, evidence):
    rca = stored_rca(repository, alert, evidence, "det-1")
    assert client.get(f"/rca/{rca.id}/rating").json() == {"rca_id": str(rca.id), "rating": None}


# ----- R4: who may rate ----------------------------------------------------


def test_no_token_is_401(client, repository, alert, evidence):
    rca = stored_rca(repository, alert, evidence, "det-1")
    response = rate(client, rca.id, headers={}, rating="right")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"


@pytest.mark.parametrize(
    "bad",
    [
        token(exp=datetime.now(timezone.utc) - timedelta(minutes=1)),  # expired
        token(typ="refresh"),  # not an access token
        "not-a-jwt",
    ],
)
def test_a_bad_token_is_401(client, repository, alert, evidence, bad):
    rca = stored_rca(repository, alert, evidence, "det-1")
    assert rate(client, rca.id, headers=as_user(bad), rating="right").status_code == 401


def test_a_token_from_an_unknown_key_is_401(client, repository, alert, evidence):
    import jwt
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    other = ec.generate_private_key(ec.SECP256R1()).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    forged = jwt.decode(token(), options={"verify_signature": False})
    forged_token = jwt.encode(forged, other, algorithm="ES256", headers={"kid": "elsewhere"})
    rca = stored_rca(repository, alert, evidence, "det-1")
    assert rate(client, rca.id, headers=as_user(forged_token), rating="right").status_code == 401


def test_a_viewer_cannot_rate(client, repository, alert, evidence):
    rca = stored_rca(repository, alert, evidence, "det-1")
    response = rate(client, rca.id, headers=VIEWER, rating="right")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"
    assert client.get(f"/rca/{rca.id}/rating").json()["rating"] is None


# ----- R9: nothing to rate, or a bad rating --------------------------------


def test_rating_an_unknown_rca_is_404(client):
    assert rate(client, uuid.uuid4(), rating="right").status_code == 404
    assert client.get(f"/rca/{uuid.uuid4()}/rating").status_code == 404


@pytest.mark.parametrize(
    "body",
    [
        {"rating": "partly"},
        {"rating": "wrong", "correct_cause": "cosmic_rays"},
        {"rating": "right", "correct_cause": "disk_io"},  # a cause only goes with "wrong"
        {"rating": "wrong", "correct_cause": "cpu_saturation"},  # the cause it already said
        {"rating": "wrong", "note": "x" * 501},
        {"rating": "right", "actor_id": "someone-else"},  # the actor comes from the token
    ],
)
def test_a_bad_rating_is_422(client, repository, alert, evidence, body):
    rca = stored_rca(repository, alert, evidence, "det-1")  # cpu_saturation
    response = rate(client, rca.id, **body)
    assert response.status_code == 422
    assert client.get(f"/rca/{rca.id}/rating").json()["rating"] is None


# ----- R5, R6: the accuracy summary ----------------------------------------


def test_no_ratings_has_no_accuracy(client, repository, alert, evidence):
    stored_rca(repository, alert, evidence, "det-1")
    summary = client.get("/ratings/summary").json()
    assert summary == {
        "total": 1,
        "rated": 0,
        "right": 0,
        "wrong": 0,
        "accuracy": None,
        "by_cause": [],
        "by_source": [],
        "corrections": [],
    }


def test_three_right_and_one_wrong_is_75_percent(client, repository, alert, evidence):
    rcas = [stored_rca(repository, alert, evidence, f"det-{n}") for n in range(5)]
    llm = stored_rca(repository, alert, evidence, "det-llm", source="llm", likely_cause="memory_pressure")
    for rca in rcas[:3]:
        rate(client, rca.id, rating="right")
    rate(client, llm.id, rating="wrong", correct_cause="disk_io")

    summary = client.get("/ratings/summary").json()

    assert (summary["total"], summary["rated"], summary["right"], summary["wrong"]) == (6, 4, 3, 1)
    assert summary["accuracy"] == 0.75
    assert summary["by_cause"] == [
        {"cause": "cpu_saturation", "rated": 3, "right": 3, "accuracy": 1.0},
        {"cause": "memory_pressure", "rated": 1, "right": 0, "accuracy": 0.0},
    ]
    assert summary["by_source"] == [
        {"source": "llm", "rated": 1, "right": 0, "accuracy": 0.0},
        {"source": "template", "rated": 3, "right": 3, "accuracy": 1.0},
    ]
    assert summary["corrections"] == [{"said": "memory_pressure", "was": "disk_io", "count": 1}]


def test_corrections_are_most_frequent_first_and_skip_wrong_without_a_cause(client, repository, alert, evidence):
    for n in range(3):
        rca = stored_rca(repository, alert, evidence, f"mem-{n}", likely_cause="memory_pressure")
        rate(client, rca.id, rating="wrong", correct_cause="disk_io" if n < 2 else "cpu_saturation")
    rate(client, stored_rca(repository, alert, evidence, "bare").id, rating="wrong")

    assert client.get("/ratings/summary").json()["corrections"] == [
        {"said": "memory_pressure", "was": "disk_io", "count": 2},
        {"said": "memory_pressure", "was": "cpu_saturation", "count": 1},
    ]


# ----- R8: demo reset takes ratings with their RCA --------------------------


def test_a_reset_rca_leaves_the_summary_and_its_rating_hides(client, repository, alert, evidence):
    hidden = stored_rca(repository, alert, evidence, "det-1")
    kept = stored_rca(repository, alert, evidence, "det-2")
    rate(client, hidden.id, rating="wrong", correct_cause="disk_io")
    kept_rating = rate(client, kept.id, rating="right").json()

    client.post("/demo/reset", json={"alert_ids": ["det-1"]})

    summary = client.get("/ratings/summary").json()
    assert (summary["total"], summary["rated"], summary["right"]) == (1, 1, 1)
    assert client.get(f"/rca/{hidden.id}/rating").status_code == 404
    assert rate(client, hidden.id, rating="right").status_code == 404
    assert client.get(f"/rca/{kept.id}/rating").json()["rating"] == kept_rating
    assert client.get("/ratings/summary", params={"include_reset": True}).json()["rated"] == 2
