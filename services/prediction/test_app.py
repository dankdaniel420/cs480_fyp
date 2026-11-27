"""
The consumer in app.py: a batch off the queue is scored per host with the committed
MoE bundle, every scored bucket is published for monitoring, and each flagged host's
newest bucket goes to the judge. The judge is an httpx MockTransport and blob storage
a dict, so no network is needed.
"""

import asyncio
import io
import json
import sys
from pathlib import Path

import httpx
import joblib
import pandas as pd
import pytest
from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError

REPO_ROOT = Path(__file__).resolve().parents[2]
# As the prediction image lays them out: the service, `moe`, and `messaging`.
sys.path[:0] = [
    str(REPO_ROOT / "services" / "prediction"),
    str(REPO_ROOT / "ml" / "pyod"),
    str(REPO_ROOT / "infra" / "local"),
]

import app as service  # noqa: E402
import moe  # noqa: E402

REAL_BUNDLE = REPO_ROOT / "models" / "pyod" / "moe_w1_005_Standard_prc_p99_min1_v2_joint.joblib"
BUNDLE = moe.load(REAL_BUNDLE)
BUSY, CALM = "4595.ldn.domain.net", "8604.she.domain.net"
TIMES = pd.date_range("2026-08-01 00:00", periods=6, freq="15min", tz="UTC")
CLEANED = {v: k for k, v in moe.RENAME_MAP.items()}


def readings(host: str, busy: bool) -> dict:
    """The host's last training readings, as calm as it gets; busy adds a load of 15 per core."""
    baseline = BUNDLE["baseline"].get(host, BUNDLE["baseline"][CALM])  # an untrained host borrows one
    calm = {CLEANED[c]: float(v) for c, v in baseline.items()}
    return {**calm, "LoadAvg": 60.0} if busy else calm


def batch(times=TIMES, hosts=((BUSY, True), (CALM, False))) -> bytes:
    rows = [
        {"event_time": t.isoformat(), "host_id": host, "metric_name": metric, "value": value}
        for t in times
        for host, busy in hosts
        for metric, value in readings(host, busy).items()
    ]
    return pd.DataFrame(rows).to_csv(index=False).encode()


class Message:
    def __init__(self, body: bytes):
        self.body, self.headers, self.outcome = body, {"batch_id": "20260801T013000Z/feed.csv"}, None

    async def ack(self):
        self.outcome = "ack"

    async def reject(self, requeue):
        self.outcome = f"reject(requeue={requeue})"


def consume(body: bytes) -> Message:
    message = Message(body)
    asyncio.run(service.on_message(message))
    return message


class Blobs:
    """Blob storage as a dict of (container, name) -> bytes, with the calls the service makes."""

    def __init__(self):
        self.store: dict[tuple[str, str], bytes] = {}

    def get_blob_client(self, container, name):
        blobs = self

        class Client:
            def download_blob(self):
                if (container, name) not in blobs.store:
                    raise ResourceNotFoundError("missing")
                return type("Download", (), {"readall": lambda _: blobs.store[(container, name)]})()

        return Client()

    def get_container_client(self, container):
        blobs = self

        class Container:
            def create_container(self):
                if any(c == container for c, _ in blobs.store):
                    raise ResourceExistsError("exists")

            def upload_blob(self, name, data, overwrite):
                blobs.store[(container, name)] = data.encode() if isinstance(data, str) else data

        return Container()


@pytest.fixture(autouse=True)
def fresh_service(monkeypatch, tmp_path):
    monkeypatch.setattr(service, "state", {})
    monkeypatch.setattr(service, "STATE_PATH", str(tmp_path / "state.json"))
    monkeypatch.setattr(service, "bundle", dict(BUNDLE))


@pytest.fixture
def blobs(monkeypatch):
    blobs = Blobs()
    monkeypatch.setattr(service, "blob_service", lambda: blobs)
    return blobs


@pytest.fixture
def published(monkeypatch, blobs):
    sent = []
    monkeypatch.setattr(service.publisher, "publish", lambda *args, **kwargs: sent.append((args, kwargs)))
    return sent


@pytest.fixture
def judge(monkeypatch):
    judge = {"status": 200, "flags": []}

    def handle(request: httpx.Request) -> httpx.Response:
        judge["flags"].append(json.loads(request.content))
        return httpx.Response(judge["status"], json={})

    real = httpx.AsyncClient
    monkeypatch.setattr(service.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handle), **kw))
    return judge


def test_only_the_busy_hosts_newest_bucket_goes_to_the_judge(judge, published):
    assert consume(batch()).outcome == "ack"

    (flag,) = judge["flags"]
    assert flag["host"] == BUSY and flag["source_service"] == "prediction"
    assert flag["source_id"] == f"20260801T013000Z/feed.csv:{BUSY}"
    assert 0 <= flag["score"] <= 1 and "load" in flag["detail"] and "01:15 UTC" in flag["detail"]
    assert flag["observed_at"] == "2026-08-01T01:15:00+00:00"


def test_every_scored_bucket_is_archived_and_published_for_monitoring(judge, published, blobs):
    consume(batch())

    ((args, kwargs),) = published
    assert args == ("predictions", "20260801T013000Z/feed.csv") and kwargs["topic"] == "predictions"
    archived = pd.read_csv(io.BytesIO(blobs.store[("predictions", "20260801T013000Z/feed.csv")]))
    assert list(archived.columns) == service.COLUMNS
    assert len(archived) == 12  # 6 buckets x 2 hosts, flagged or not
    assert set(archived["model_version"]) == {"moe_w1_005_Standard_prc_p99_min1_v2_joint"}
    assert archived.groupby("host")["flagged"].all().to_dict() == {BUSY: True, CALM: False}


def test_buckets_already_scored_are_not_scored_again(judge, published):
    consume(batch())
    consume(batch())
    consume(batch(TIMES.shift(6)))

    assert len(judge["flags"]) == 2 and len(published) == 2
    assert service.health()["hosts"][BUSY]["last_scored"] == TIMES.shift(6)[-1].isoformat()


def test_the_carry_over_survives_a_restart(judge, published, tmp_path):
    consume(batch())
    saved = json.loads((tmp_path / "state.json").read_text())
    assert saved[BUSY]["time"] == TIMES[-1].isoformat() and saved[BUSY]["last"]["load_avg"] == 60.0


def test_a_host_the_model_was_not_trained_on_is_skipped(judge, published):
    assert consume(batch(hosts=(("new.lab.domain.net", True),))).outcome == "ack"
    assert judge["flags"] == [] and published == []


def test_a_failed_publish_is_logged_and_the_judge_still_gets_the_flag(judge, blobs, monkeypatch, caplog):
    def down(*args, **kwargs):
        raise RuntimeError("broker down")

    monkeypatch.setattr(service.publisher, "publish", down)
    assert consume(batch()).outcome == "ack"
    assert "could not publish predictions" in caplog.text and len(judge["flags"]) == 1


def test_a_judge_that_is_down_is_logged_and_the_batch_still_acked(judge, published, caplog):
    judge["status"] = 503

    assert consume(batch()).outcome == "ack"
    assert f"judge submit failed for {BUSY}" in caplog.text


def test_without_a_model_batches_are_dropped_not_dead_lettered(judge, published, monkeypatch):
    monkeypatch.setattr(service, "bundle", None)

    assert consume(batch()).outcome == "ack"
    assert service.health()["hosts"] == {} and judge["flags"] == []


def test_a_batch_that_cannot_be_read_goes_to_the_dead_letter_queue(judge, published):
    assert consume(b"not,a,cleaned\nbatch,at,all\n").outcome == "reject(requeue=False)"
    assert judge["flags"] == []


def test_a_promoted_model_is_loaded_on_the_next_batch(judge, published, blobs):
    promoted = {**BUNDLE, "version": "ignored"}
    buffer = io.BytesIO()
    joblib.dump(promoted, buffer)
    blobs.store[("models", "moe/moe_20261029T000000Z.joblib")] = buffer.getvalue()
    blobs.store[("models", "moe/current.json")] = json.dumps(
        {"version": "moe_20261029T000000Z", "blob": "moe/moe_20261029T000000Z.joblib"}
    ).encode()

    consume(batch())

    assert service.health()["model_version"] == "moe_20261029T000000Z"
    archived = pd.read_csv(io.BytesIO(blobs.store[("predictions", "20260801T013000Z/feed.csv")]))
    assert set(archived["model_version"]) == {"moe_20261029T000000Z"}

    # The same pointer again is a no-op: the loaded bundle object stays.
    loaded = service.bundle
    service.refresh_model()
    assert service.bundle is loaded


def test_storage_being_down_keeps_the_current_model(judge, published, monkeypatch, caplog):
    def down():
        raise RuntimeError("storage down")

    monkeypatch.setattr(service, "blob_service", down)
    assert consume(batch()).outcome == "ack"
    assert "could not check for a promoted model" in caplog.text
    assert service.health()["model_version"] == "moe_w1_005_Standard_prc_p99_min1_v2_joint"


@pytest.mark.parametrize("model_present", [True, False])
def test_startup_loads_what_it_can_then_consumes_the_subscription(monkeypatch, tmp_path, model_present):
    consumed = {}

    async def consume_forever(on_message):
        consumed["callback"] = on_message
        await asyncio.Event().wait()  # runs until cancelled, like the real one

    (tmp_path / "state.json").write_text(json.dumps({BUSY: {"time": TIMES[0].isoformat()}}))
    monkeypatch.setattr(service, "MODEL_PATH", str(REAL_BUNDLE if model_present else tmp_path / "missing.joblib"))
    monkeypatch.setattr(service, "bundle", None)  # as a fresh process starts
    monkeypatch.setattr(service.consumer, "consume_forever", consume_forever)

    async def run():
        async with service.lifespan(service.app):
            await asyncio.sleep(0)  # let the consume task start
            health = service.health()
            assert health["model_loaded"] is model_present
            assert health["hosts"] == {BUSY: {"last_scored": TIMES[0].isoformat()}}
            assert consumed["callback"] is service.on_message

    asyncio.run(run())
    assert service.consume_task.done()
