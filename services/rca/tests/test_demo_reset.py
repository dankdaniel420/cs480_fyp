"""Demo reset hides the RCAs of injected alerts: never deleted, out of default reads, never investigated again."""

from app import api as deps
from app.summary import build_template


def _stored(repository, alert, evidence, alert_id):
    return repository.add(build_template(alert.model_copy(update={"alert_id": alert_id}), evidence, []))


def test_reset_hides_only_the_named_alerts(repository, alert, evidence):
    hidden = _stored(repository, alert, evidence, "det-1")
    kept = _stored(repository, alert, evidence, "det-2")

    assert repository.reset(["det-1", "never-seen"]) == 1

    assert repository.list(10) == [kept]
    assert repository.get(hidden.id) is None
    assert repository.get(kept.id) == kept
    assert repository.get(hidden.id, include_reset=True).reset_at is not None
    assert {r.id for r in repository.list(10, include_reset=True)} == {hidden.id, kept.id}


def test_reset_is_idempotent_and_an_empty_list_hides_nothing(repository, alert, evidence):
    _stored(repository, alert, evidence, "det-1")

    assert repository.reset([]) == 0
    assert repository.reset(["det-1"]) == 1
    assert repository.reset(["det-1"]) == 0


def test_a_hidden_alert_still_counts_as_investigated(repository, alert, evidence):
    stored = _stored(repository, alert, evidence, "det-1")
    repository.reset(["det-1"])
    assert repository.get_by_alert("det-1").id == stored.id


def test_reset_hides_by_alert_id_over_http(client, repository, alert, evidence):
    hidden = _stored(repository, alert, evidence, "det-1")
    kept = _stored(repository, alert, evidence, "det-2")

    response = client.post("/demo/reset", json={"alert_ids": ["det-1", "never-seen"]})

    assert response.status_code == 200
    assert response.json() == {"hidden": 1}
    assert [r["id"] for r in client.get("/rca").json()] == [str(kept.id)]
    assert client.get(f"/rca/{hidden.id}").status_code == 404
    assert client.get(f"/rca/{kept.id}").status_code == 200


def test_include_reset_shows_the_hidden_rca(client, repository, alert, evidence):
    hidden = _stored(repository, alert, evidence, "det-1")
    client.post("/demo/reset", json={"alert_ids": ["det-1"]})

    listed = client.get("/rca", params={"include_reset": "true"}).json()
    assert [r["id"] for r in listed] == [str(hidden.id)]
    assert listed[0]["reset_at"] is not None
    assert client.get(f"/rca/{hidden.id}", params={"include_reset": "true"}).json()["reset_at"] is not None


def test_http_reset_is_idempotent_and_empty_list_is_zero(client, repository, alert, evidence):
    _stored(repository, alert, evidence, "det-1")

    assert client.post("/demo/reset", json={"alert_ids": ["det-1"]}).json() == {"hidden": 1}
    assert client.post("/demo/reset", json={"alert_ids": ["det-1"]}).json() == {"hidden": 0}
    assert client.post("/demo/reset", json={"alert_ids": []}).json() == {"hidden": 0}


def test_reset_needs_a_list_of_ids(client):
    assert client.post("/demo/reset", json={"alert_ids": "det-1"}).status_code == 422


def test_the_poller_does_not_requeue_a_reset_alert(repository, alert, evidence, monkeypatch):
    _stored(repository, alert, evidence, "det-1")
    repository.reset(["det-1"])
    verdicts = [alert.model_copy(update={"alert_id": "det-1"}), alert.model_copy(update={"alert_id": "det-2"})]
    monkeypatch.setattr(deps, "get_repository", lambda: repository)
    monkeypatch.setattr(deps, "fetch_confirmed_verdicts", lambda _client: verdicts)

    assert [a.alert_id for a in deps.new_confirmed_alerts(None, set())] == ["det-2"]
