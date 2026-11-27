"""
The consumer in app.py: a batch off the queue is scored, and a host over its
line becomes one flag per episode at the judge. The model is the committed one
(test_tranad.py's), and the judge an httpx MockTransport, so this needs no network.
"""

import asyncio
import json
import os
import sys
from pathlib import Path

import httpx
import pandas as pd
import pytest
from fastapi.testclient import TestClient

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "infra" / "local"))  # the image ships infra/local/messaging as `messaging`
os.environ.setdefault("JUDGE_URL", "http://judge.test/submit")

import app as service  # noqa: E402
from test_tranad import BUNDLE, START, _batch, _quiet  # noqa: E402

STEP = pd.Timedelta("15min")
INJECT = "20260801T030000Z/inject-spike.csv"  # a demo injection's batch_id: the archived blob name, with inject-


class Message:
    def __init__(self, body: bytes, batch_id: str = "20260801T000000Z/feed.csv"):
        self.body, self.headers, self.outcome = body, {"batch_id": batch_id}, None

    async def ack(self):
        self.outcome = "ack"

    async def reject(self, requeue):
        self.outcome = f"reject(requeue={requeue})"


class Judge:
    """The judge's /submit, recording what it was sent and the batch /health showed meanwhile."""

    def __init__(self):
        self.status, self.submits, self.health_batch = 201, [], []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.submits.append(json.loads(request.content))
        self.health_batch.append(service.health()["last_batch"])
        return httpx.Response(self.status, json={})


@pytest.fixture(autouse=True)
def fresh_service(monkeypatch):
    monkeypatch.setattr(service, "detector", service.tranad.Detector(BUNDLE))
    monkeypatch.setattr(service, "active", set())
    monkeypatch.setattr(service, "injected", {})
    monkeypatch.setattr(service, "injected_hosts", set())
    monkeypatch.setattr(service, "latest", {"batch": None, "bucket": None, "scored": 0, "over": []})
    monkeypatch.setattr(service, "real_scores", {})
    monkeypatch.setattr(service, "injected_scores", {})


@pytest.fixture
def judge(monkeypatch):
    judge, real = Judge(), httpx.AsyncClient
    monkeypatch.setattr(service.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(judge.handle), **kw))
    return judge


@pytest.fixture
def host() -> str:
    return next(iter(service.detector.hosts))


def consume(body: bytes, batch_id: str = "20260801T000000Z/feed.csv") -> Message:
    message = Message(body, batch_id)
    asyncio.run(service.on_message(message))
    return message


def quiet(host: str, at: int, n: int = 1) -> bytes:
    """n ordinary buckets from bucket `at` on."""
    return _batch({host: [_quiet(service.detector, host)] * n}, START + at * STEP)


def spike(host: str, at: int) -> bytes:
    """One bucket at `at` whose wait time is 20 times the host's training range."""
    return _batch({host: [_quiet(service.detector, host, **{"Avg Wait": 20})]}, START + at * STEP)


def cell(host: str, at: int = 12) -> float:
    return service.detector.frame.at[START + at * STEP, (host, "Avg Wait")]


def reset() -> dict:
    return TestClient(service.app).post("/demo/reset").json()


def test_a_quiet_batch_is_scored_and_nothing_is_sent(judge, host):
    message = consume(quiet(host, 0, 12))

    assert message.outcome == "ack" and judge.submits == []
    health = service.health()
    assert health["scored"] == 1 and health["over"] == [] and health["flagged"] == []
    assert health["last_bucket"] == (START + 11 * STEP).isoformat() and health["history_buckets"] == 12


def test_an_anomalous_host_goes_to_the_judge(judge, host):
    consume(quiet(host, 0, 12))
    assert consume(spike(host, 12), "20260801T030000Z/spike.csv").outcome == "ack"

    (flag,) = judge.submits
    assert flag["host"] == host and flag["source_service"] == "detection"
    assert flag["source_id"] == "20260801T030000Z/spike.csv" and flag["score"] > 0.9
    assert flag["detail"].startswith("TranAD's anomaly score for the 2026-08-01 03:00 UTC bucket is ")
    assert "Avg Wait" in flag["detail"]
    # /health moves on to a batch only once its flags are sent, so a caller that
    # waits for the batch there sees the host flagged, never over but not yet flagged.
    assert judge.health_batch == ["20260801T000000Z/feed.csv"]
    health = service.health()
    assert health["last_batch"] == "20260801T030000Z/spike.csv" and health["over"] == health["flagged"] == [host]


def test_a_host_is_flagged_once_per_episode(judge, host):
    consume(quiet(host, 0, 12))
    consume(spike(host, 12))
    consume(spike(host, 13))  # still over: already flagged
    assert [f["host"] for f in judge.submits] == [host]

    consume(quiet(host, 14, 10))  # back under once the spikes have left the window: the episode is over
    assert service.health()["flagged"] == []

    consume(spike(host, 24))  # a new episode
    assert [f["host"] for f in judge.submits] == [host, host]


def test_a_flag_the_judge_did_not_take_is_sent_again_next_batch(judge, host):
    consume(quiet(host, 0, 12))
    judge.status = 503
    assert consume(spike(host, 12)).outcome == "ack"  # the batch itself was fine
    assert len(judge.submits) == 1 and service.health()["flagged"] == []

    judge.status = 201
    consume(spike(host, 13))
    assert len(judge.submits) == 2 and service.health()["flagged"] == [host]


def test_a_batch_that_cannot_be_read_goes_to_the_dead_letter_queue(judge):
    message = consume(b"not,a,cleaned\nbatch,at,all\n")

    assert message.outcome == "reject(requeue=False)"
    assert judge.submits == [] and service.health()["last_batch"] is None


def test_startup_loads_the_model_then_consumes_the_subscription(monkeypatch):
    consumed = {}

    async def consume_forever(on_message):
        consumed["callback"] = on_message
        await asyncio.Event().wait()  # runs until cancelled, like the real one

    monkeypatch.setattr(service, "MODEL_PATH", str(BUNDLE))
    monkeypatch.setattr(service.consumer, "consume_forever", consume_forever)
    monkeypatch.setattr(service, "detector", None)

    before = service.health()
    assert not before["model_loaded"] and not before["servicebus_connected"]
    assert before["history_buckets"] == 0 and before["unknown_hosts"] == []

    async def run():
        async with service.lifespan(service.app):
            await asyncio.sleep(0)  # let the consume task start
            assert service.health()["model_loaded"]
            assert len(service.detector.hosts) == 24
            assert consumed["callback"] is service.on_message

    asyncio.run(run())
    assert service.consume_task.done()


def test_every_scored_bucket_is_kept_for_the_host(judge, host):
    consume(quiet(host, 0, 12))  # scores bucket 11
    consume(quiet(host, 12, 1), "20260801T030000Z/feed.csv")  # then bucket 12
    rows = TestClient(service.app).get(f"/scores/{host}").json()

    assert [r["time"] for r in rows] == [(START + at * STEP).isoformat() for at in (11, 12)]
    assert all(r["simulated"] is False and 0 <= r["ratio"] < 0.1 and r["score"] == 0.0 for r in rows)


def test_an_injected_batch_overrides_the_bucket_it_scored_and_the_real_score_returns_on_drop(judge, host):
    consume(quiet(host, 0, 12))
    consume(quiet(host, 12, 1))  # real score for bucket 12
    consume(spike(host, 12), "20260801T030000Z/inject-3f2a.csv")  # same bucket as the quiet one before it

    client = TestClient(service.app)
    (row,) = [r for r in client.get(f"/scores/{host}").json() if r["time"].startswith("2026-08-01T03:00")]
    assert row["simulated"] is True and row["ratio"] > 1
    assert row["score"] == round(1 - 1 / row["ratio"], 4)

    assert service.drop_injected() == 1
    rows = client.get(f"/scores/{host}").json()
    assert [r["simulated"] for r in rows] == [False, False]
    assert rows[1]["ratio"] < 0.1 and rows[1]["score"] == 0.0
    assert service.drop_injected() == 0


def test_scores_filter_by_since_and_until_inclusive(judge, host):
    consume(quiet(host, 0, 12))
    for at in range(12, 16):
        consume(quiet(host, at, 1))  # buckets 11..15
    client = TestClient(service.app)
    times = [(START + at * STEP) for at in range(11, 16)]

    rows = client.get(f"/scores/{host}", params={"since": times[1].isoformat(), "until": times[3].isoformat()}).json()
    assert [r["time"] for r in rows] == [t.isoformat() for t in times[1:4]]
    # a naive timestamp is read as UTC
    naive = client.get(f"/scores/{host}", params={"since": times[4].replace(tzinfo=None).isoformat()}).json()
    assert [r["time"] for r in naive] == [times[4].isoformat()]


def test_scores_are_trimmed_to_the_newest_buckets(judge, host, monkeypatch):
    monkeypatch.setattr(service, "SCORE_BUCKETS", 3)
    consume(quiet(host, 0, 12))
    for at in range(12, 16):
        consume(quiet(host, at, 1))  # buckets 11..15 scored, only the newest 3 kept

    times = [r["time"] for r in TestClient(service.app).get(f"/scores/{host}").json()]
    assert times == [(START + at * STEP).isoformat() for at in (13, 14, 15)]


def test_injected_scores_are_trimmed_on_their_own(judge, host, monkeypatch):
    monkeypatch.setattr(service, "SCORE_BUCKETS", 2)
    consume(quiet(host, 0, 12))
    for at in range(12, 15):
        consume(spike(host, at), "20260801T000000Z/inject-1.csv")

    rows = TestClient(service.app).get(f"/scores/{host}").json()
    assert [(r["time"], r["simulated"]) for r in rows] == [
        ((START + 11 * STEP).isoformat(), False),
        ((START + 13 * STEP).isoformat(), True),
        ((START + 14 * STEP).isoformat(), True),
    ]
    assert service.drop_injected() == 2


def test_scores_for_an_unknown_host_are_empty(judge):
    response = TestClient(service.app).get("/scores/not-a-host")
    assert response.status_code == 200 and response.json() == []


def test_a_demo_injection_overrides_its_cell_and_reset_restores_it(judge, host):
    consume(quiet(host, 0, 13))
    real = cell(host)

    consume(spike(host, 12), INJECT)
    assert cell(host) > real

    # Every metric of the host's bucket was overwritten, and the spike flagged the host.
    assert reset() == {"restored": len(service.detector.metrics), "hosts": [host]}
    assert cell(host) == real
    assert reset() == {"restored": 0, "hosts": []}  # idempotent


def test_reset_clears_the_host_an_injection_flagged_and_the_next_real_batch_is_judged_fresh(judge, host):
    consume(quiet(host, 0, 13))
    consume(spike(host, 12), INJECT)
    assert service.health()["flagged"] == [host]

    reset()
    assert service.health()["flagged"] == []

    consume(quiet(host, 13))  # real and quiet, on the restored history: nothing to send
    assert len(judge.submits) == 1


def test_a_cell_injected_twice_is_restored_to_its_real_value(judge, host):
    consume(quiet(host, 0, 13))
    real = cell(host)

    consume(spike(host, 12), INJECT)
    consume(spike(host, 12), INJECT)
    assert reset()["restored"] == len(service.detector.metrics)
    assert cell(host) == real


def test_a_real_batch_records_nothing(judge, host):
    consume(quiet(host, 0, 13))
    consume(spike(host, 12))  # a real spike, not a demo injection

    assert service.injected == {} and service.injected_hosts == set()
    assert reset() == {"restored": 0, "hosts": []}


def test_reset_also_drops_the_injected_scores(judge, host):
    consume(quiet(host, 0, 13))
    consume(spike(host, 12), INJECT)
    client = TestClient(service.app)
    assert any(r["simulated"] for r in client.get(f"/scores/{host}").json())

    reset()

    assert not any(r["simulated"] for r in client.get(f"/scores/{host}").json())
