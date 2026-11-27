"""
The service end to end, in process: predictions arrive off the topic, /performance
scores them against the clean archive, and a retrain then a promotion change the
model prediction serves.
"""

import asyncio
import json
import time
from dataclasses import replace

import pandas as pd
import pytest
from app import api, main
from conftest import BUNDLE, FRAMES, HOSTS, TIMES, as_user, csv_bytes, predicted, token


class Message:
    def __init__(self, body: bytes):
        self.body, self.headers, self.outcome = body, {"batch_id": "20261029T000000Z/feed.csv"}, None

    async def ack(self):
        self.outcome = "ack"

    async def reject(self, requeue):
        self.outcome = f"reject(requeue={requeue})"


def deliver(body: bytes) -> str:
    message = Message(body)
    asyncio.run(main.on_message(message))
    return message.outcome


@pytest.fixture
def stored(client, repository, monkeypatch):
    monkeypatch.setattr(main, "get_repository", lambda: repository)
    assert deliver(csv_bytes(predicted(FRAMES))) == "ack"
    return repository


def test_a_batch_is_stored_once_however_often_it_is_delivered(stored):
    assert len(stored.predictions(BUNDLE["version"], TIMES[0])) == 2 * len(TIMES)
    assert deliver(csv_bytes(predicted(FRAMES))) == "ack"
    assert len(stored.predictions(BUNDLE["version"], TIMES[0])) == 2 * len(TIMES)


def test_an_unreadable_batch_is_dead_lettered(stored):
    assert deliver(b"time,host\nnot,enough\n") == "reject(requeue=False)"


def test_a_database_that_is_down_gets_the_batch_again(stored, monkeypatch):
    def down(frame):
        raise ConnectionError("db down")

    monkeypatch.setattr(stored, "add_predictions", down)
    assert deliver(csv_bytes(predicted(FRAMES))) == "reject(requeue=True)"


def test_performance_over_each_window(client, stored):
    body = client.get("/performance").json()

    assert body["model_version"] == "moe_w1_005_Standard_prc_p99_min1_v2_joint"
    assert pd.Timestamp(body["as_of"]) == TIMES[-1]
    assert {name: w["buckets"] for name, w in body["windows"].items()} == {"24h": 192, "7d": 1344, "30d": 1920}
    day = body["windows"]["24h"]
    assert day["tp"] >= 20 and day["recall"] > 0.8  # the overloaded hours are caught
    assert day["experts"]["load"]["tp"] >= 20
    assert len(body["daily"]) == 10 and set(body["per_host_7d"]) == set(HOSTS)
    assert set(body["retrain"]) == {"recommended", "reasons"}
    assert body["targets"] == {"max_fpr": 0.05, "min_recall": 0.8}


def test_performance_before_any_clean_data(client, clean_container):
    clean_container.blobs.clear()
    body = client.get("/performance").json()
    assert body["as_of"] is None and body["windows"] is None and body["retrain"]["recommended"] is False


def test_another_versions_performance_is_its_own_rows(client, stored):
    body = client.get("/performance", params={"version": "moe_never"}).json()
    assert body["windows"]["7d"]["buckets"] == 0


def test_the_baked_in_model_is_listed_as_current(client):
    assert client.get("/models").json() == {
        "current": "moe_w1_005_Standard_prc_p99_min1_v2_joint",
        "versions": [{"version": "moe_w1_005_Standard_prc_p99_min1_v2_joint", "status": "current"}],
    }


@pytest.mark.parametrize(
    "headers, code",
    [
        ({}, 401),
        (as_user("not-a-token"), 401),
        (as_user(token(perms=("monitoring:read",))), 403),
        (as_user(token(typ="refresh")), 401),
    ],
)
def test_retrain_and_promote_need_a_verified_models_retrain_permission(client, headers, code):
    assert client.post("/models/retrain", headers=headers).status_code == code
    assert client.post("/models/x/promote", headers=headers).status_code == code


def wait_for(client, version: str) -> dict:
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        row = next(v for v in client.get("/models").json()["versions"] if v["version"] == version)
        if row["status"] != "training":
            return row
        time.sleep(0.2)
    raise AssertionError(f"{version} still training")


def test_retrain_then_promote(client, models_container):
    response = client.post("/models/retrain", headers=as_user(token()))
    assert response.status_code == 202
    version = response.json()["version"]

    row = wait_for(client, version)
    assert row["status"] == "candidate", row["error"]
    assert row["holdout"]["hosts"] == 2 and row["holdout"]["current"]["version"] == "moe_w1_005_Standard_prc_p99_min1_v2_joint"
    assert {"f1", "fpr", "experts"} <= set(row["holdout"]["candidate"])
    assert f"moe/{version}.joblib" in models_container.blobs

    # Whatever the gate makes of this synthetic holdout, a reason always gets it through.
    promoted = client.post(f"/models/{version}/promote", json={"reason": "retrain and promote test"}, headers=as_user(token()))
    assert promoted.status_code == 200
    assert promoted.json()["status"] == "current" and promoted.json()["promoted_by"] == "Ada Admin"
    assert json.loads(models_container.blobs["moe/current.json"]) == {"version": version, "blob": f"moe/{version}.joblib"}

    listing = client.get("/models").json()
    assert listing["current"] == version
    assert {v["version"]: v["status"] for v in listing["versions"]} == {version: "current", "moe_w1_005_Standard_prc_p99_min1_v2_joint": "retired"}
    assert client.get("/performance").json()["model_version"] == version

    # Promoted already: it isn't a candidate any more.
    assert client.post(f"/models/{version}/promote", headers=as_user(token())).status_code == 409


def test_one_retrain_at_a_time(client):
    assert api._retraining.acquire(blocking=False)
    try:
        assert client.post("/models/retrain", headers=as_user(token())).status_code == 409
    finally:
        api._retraining.release()


def test_promoting_an_unknown_version_is_404(client):
    assert client.post("/models/moe_nope/promote", headers=as_user(token())).status_code == 404


def test_health_and_readiness(client, repository, monkeypatch):
    assert client.get("/health").json() == {"status": "ok", "servicebus_connected": False}
    assert client.get("/health/ready").json() == {"status": "ready"}
    monkeypatch.setattr(repository, "healthy", lambda: False)
    assert client.get("/health/ready").status_code == 503


def test_without_blob_storage_the_reads_say_so(monkeypatch):
    from app.main import create_app
    from fastapi.testclient import TestClient

    api.get_clean_data.cache_clear()
    api.get_model_store.cache_clear()
    monkeypatch.setattr(api, "settings", replace(api.settings, storage_connection_string=None))
    with TestClient(create_app()) as plain:
        assert plain.get("/performance").status_code == 503


def test_startup_consumes_the_subscription_when_one_is_set(monkeypatch):
    consumed = {}

    async def consume_forever(on_message):
        consumed["callback"] = on_message
        await asyncio.Event().wait()

    monkeypatch.setattr(main.consumer, "consume_forever", consume_forever)
    monkeypatch.setattr(main, "settings", replace(main.settings, servicebus_subscription="monitoring"))

    async def run():
        async with main.lifespan(main.app):
            await asyncio.sleep(0)
            assert consumed["callback"] is main.on_message

    asyncio.run(run())


def test_an_injected_batch_is_skipped_and_the_real_one_still_counts(repository, monkeypatch):
    monkeypatch.setattr(main, "get_repository", lambda: repository)
    injected = Message(csv_bytes(predicted(FRAMES)))
    injected.headers["batch_id"] = "20261029T000000Z/inject-3f2a9c.csv"

    asyncio.run(main.on_message(injected))

    assert injected.outcome == "ack"
    assert len(repository.predictions(BUNDLE["version"], TIMES[0])) == 0
    assert deliver(csv_bytes(predicted(FRAMES))) == "ack"
    assert len(repository.predictions(BUNDLE["version"], TIMES[0])) == 2 * len(TIMES)


def candidate(repository, version, cand, curr, labelled=None, status="candidate"):
    metrics = lambda f1, fpr: {"f1": f1, "fpr": fpr}  # noqa: E731
    repository.save_version(
        {
            "version": version,
            "status": status,
            "holdout": {"candidate": metrics(*cand), "current": metrics(*curr), "labelled": labelled},
        }
    )


def test_models_carry_the_gates_verdict_and_reasons(client, repository):
    candidate(repository, "moe_bad", (0.39, 0.0274), (0.62, 0.0101))
    candidate(repository, "moe_good", (0.7, 0.01), (0.62, 0.0101))
    repository.save_version({"version": "moe_failed", "status": "failed", "error": "x"})

    by_version = {v["version"]: v for v in client.get("/models").json()["versions"]}
    assert by_version["moe_bad"]["verdict"] == "worse"
    assert by_version["moe_bad"]["reasons"][0] == "F1 0.39 vs 0.62, false-positive rate 2.74% vs 1.01%"
    assert by_version["moe_good"]["verdict"] == "better"
    assert "verdict" not in by_version["moe_failed"]


def test_a_worse_candidate_needs_a_reason_of_ten_characters(client, repository, models_container):
    candidate(repository, "moe_bad", (0.39, 0.0274), (0.62, 0.0101))
    url = "/models/moe_bad/promote"

    refused = client.post(url, headers=as_user(token()))  # an old tab sends no body at all
    detail = refused.json()["detail"]
    assert refused.status_code == 409 and "scored worse" in detail and "F1 0.39 vs 0.62" in detail
    assert client.post(url, json={"reason": "   too short "}, headers=as_user(token())).status_code == 409
    assert client.post(url, json={"reason": "x" * 501}, headers=as_user(token())).status_code == 422
    assert "moe/current.json" not in models_container.blobs  # nothing changed

    reason = "testing the gate on the demo stack"
    promoted = client.post(url, json={"reason": f"  {reason}  "}, headers=as_user(token()))
    assert promoted.status_code == 200
    assert promoted.json()["status"] == "current" and promoted.json()["promote_reason"] == reason
    assert repository.get_version("moe_bad")["promote_reason"] == reason
    assert json.loads(models_container.blobs["moe/current.json"])["version"] == "moe_bad"


def test_a_candidate_that_is_not_worse_promotes_without_a_reason(client, repository):
    candidate(repository, "moe_good", (0.7, 0.01), (0.62, 0.0101))
    candidate(repository, "moe_mixed", (0.7, 0.03), (0.62, 0.01))

    assert client.post("/models/moe_mixed/promote", headers=as_user(token())).json()["promote_reason"] is None
    stored = client.post("/models/moe_good/promote", json={"reason": "operators asked for it"}, headers=as_user(token()))
    assert stored.status_code == 200 and stored.json()["promote_reason"] == "operators asked for it"


def test_the_gate_uses_the_label_check_when_there_is_one(client, repository):
    labelled = {
        "incidents": 6,
        "skipped": 0,
        "real": 3,
        "false_alarm": 3,
        "candidate": {"real_flagged": 1, "false_flagged": 1},
        "current": {"real_flagged": 2, "false_flagged": 2},
    }
    candidate(repository, "moe_drops_one", (0.62, 0.01), (0.62, 0.01), labelled)  # equal holdout
    assert client.post("/models/moe_drops_one/promote", headers=as_user(token())).status_code == 409


def test_a_promoted_versions_impact_splits_the_data_at_its_first_bucket(client, repository):
    # B2: the old model scored the first five days, the new one the last five.
    boundary = TIMES[480]
    everything = predicted(FRAMES)
    repository.add_predictions(everything[everything["time"] < boundary].assign(model_version="moe_old"))
    repository.add_predictions(everything[everything["time"] >= boundary].assign(model_version="moe_new"))
    labelled = {"incidents": 3, "skipped": 0, "real": 2, "false_alarm": 1}
    repository.save_version({"version": "moe_old", "status": "retired"})
    repository.save_version(
        {
            "version": "moe_new",
            "status": "current",
            "promoted_at": TIMES[479],
            "holdout": {"current": {"version": "moe_old"}, "labelled": labelled},
        }
    )

    body = client.get("/models/moe_new/impact").json()

    assert (body["version"], body["previous"], pd.Timestamp(body["boundary"])) == ("moe_new", "moe_old", boundary)
    assert body["labelled"] == labelled
    assert (body["before"]["version"], body["before"]["buckets"]) == ("moe_old", 2 * 480)
    assert (
        pd.Timestamp(body["before"]["from"]) == boundary - pd.Timedelta(days=7)
        and pd.Timestamp(body["before"]["to"]) == boundary
    )
    assert (body["after"]["version"], body["after"]["buckets"], body["after"]["complete"]) == ("moe_new", 2 * 480, False)
    assert {"precision", "recall", "fpr", "experts"} <= set(body["after"])


def test_an_impact_window_keeps_to_seven_days(client, repository):
    repository.add_predictions(predicted(FRAMES).assign(model_version="moe_new"))
    repository.save_version({"version": "moe_new", "status": "current", "promoted_at": TIMES[0]})

    body = client.get("/models/moe_new/impact").json()

    assert body["previous"] is None and body["before"]["buckets"] == 0
    assert body["after"]["buckets"] == 2 * 7 * 96  # 7 of the 10 days


def test_an_impact_before_the_version_has_scored_anything(client, repository):
    repository.save_version({"version": "moe_new", "status": "current", "promoted_at": TIMES[0]})
    body = client.get("/models/moe_new/impact").json()
    assert body["boundary"] is None and body["before"] is None and body["after"] is None


def test_a_version_never_promoted_has_no_impact(client, repository):
    repository.save_version({"version": "moe_cand", "status": "candidate"})
    assert client.get("/models/moe_cand/impact").status_code == 404
    assert client.get("/models/moe_nope/impact").status_code == 404
