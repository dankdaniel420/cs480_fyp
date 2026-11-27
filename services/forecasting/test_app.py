"""
The consumer in app.py: a batch off the queue becomes forecasts for the judge,
and a host forecast to breach becomes one flag per episode. The model is the
stand-in from test_forecast.py and the judge an httpx MockTransport, so this
needs neither torch nor a network.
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
os.environ.setdefault("JUDGE_FORECASTS_URL", "http://judge.test/forecasts")

import app as service  # noqa: E402
from test_forecast import DAY, START, _batch, _flat  # noqa: E402

INJECT = "20260501T000000Z/inject-hot.csv"  # a demo injection's batch_id: the archived blob name, with inject-

# Columns come out sorted, so the stand-in's levels are (cool, hot).
A_DAY = _batch({("cool.tst", "Avg_CPU"): [20.0] * DAY, ("hot.tst", "Avg_CPU"): [95.0] * DAY})


class Message:
    def __init__(self, body: bytes, batch_id: str = "20260501T000000Z/feed.csv"):
        self.body, self.headers, self.outcome = body, {"batch_id": batch_id}, None

    async def ack(self):
        self.outcome = "ack"

    async def reject(self, requeue):
        self.outcome = f"reject(requeue={requeue})"


class Judge:
    """The judge's /forecasts and /submit, recording what each was sent."""

    def __init__(self):
        self.status, self.forecasts, self.submits = 200, [], []

    def handle(self, request: httpx.Request) -> httpx.Response:
        sent = self.forecasts if request.url.path == "/forecasts" else self.submits
        sent.append(json.loads(request.content))
        return httpx.Response(self.status, json={})


@pytest.fixture(autouse=True)
def fresh_service(monkeypatch):
    monkeypatch.setattr(service, "history", service.forecast.History())
    monkeypatch.setattr(service, "active", set())
    monkeypatch.setattr(service, "injected", {})
    monkeypatch.setattr(
        service, "latest", {"batch": None, "origin": None, "seconds": None, "series": 0, "hosts": [], "history_h": None}
    )
    monkeypatch.setattr(service, "forecaster", _flat([20.0, 95.0]))


@pytest.fixture
def judge(monkeypatch):
    judge, real = Judge(), httpx.AsyncClient
    monkeypatch.setattr(service.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(judge.handle), **kw))
    return judge


def consume(body: bytes = A_DAY, batch_id: str = "20260501T000000Z/feed.csv") -> Message:
    message = Message(body, batch_id)
    asyncio.run(service.on_message(message))
    return message


def test_less_than_a_day_of_history_is_acked_but_not_forecast(judge):
    message = consume(_batch({("hot.tst", "Avg_CPU"): [95.0] * 10}))

    assert message.outcome == "ack"
    assert judge.forecasts == [] and judge.submits == []
    assert service.health()["history_hours"] == 2.5


def test_every_hosts_forecast_goes_to_the_judge_and_a_breach_is_flagged(judge):
    assert consume().outcome == "ack"

    (sent,) = judge.forecasts
    assert sent["source_id"] == "20260501T000000Z/feed.csv" and sent["horizon_h"] == service.ALERT_HORIZON_H
    assert [h["host"] for h in sent["hosts"]] == ["cool.tst", "hot.tst"]
    assert sent["history_h"] == 24.0
    (flag,) = judge.submits
    assert flag["host"] == "hot.tst" and flag["source_service"] == "forecasting" and flag["score"] > 0.99
    assert flag["observed_at"] == sent["origin"] and sent["origin"].endswith("+00:00")
    assert flag["detail"].startswith("Chronos-2 forecasts a sustained breach within 4 h: Avg_CPU over 80")
    assert flag["detail"].endswith("24 h of history.")
    assert service.health()["flagged"] == ["hot.tst"]


def test_a_host_is_flagged_once_per_episode(judge, monkeypatch):
    consume()
    consume()  # still forecast to breach: already flagged
    assert [f["host"] for f in judge.submits] == ["hot.tst"]
    assert len(judge.forecasts) == 2  # the forecasts themselves go every batch

    monkeypatch.setattr(service, "forecaster", _flat([20.0, 20.0]))
    consume()  # dropped back below the line: the episode is over
    assert service.health()["flagged"] == []

    monkeypatch.setattr(service, "forecaster", _flat([20.0, 95.0]))
    consume()  # a new episode
    assert [f["host"] for f in judge.submits] == ["hot.tst", "hot.tst"]


def test_a_flag_the_judge_did_not_take_is_sent_again_next_batch(judge):
    judge.status = 503
    assert consume().outcome == "ack"  # the batch itself was fine
    assert len(judge.submits) == 1 and service.health()["flagged"] == []

    judge.status = 200
    consume()
    assert len(judge.submits) == 2 and service.health()["flagged"] == ["hot.tst"]


def hot() -> float:
    return service.history.frame[("hot.tst", "Avg_CPU")].iloc[-1]


def test_a_demo_injection_overrides_its_cells_and_reset_restores_them(judge):
    consume()
    assert hot() == 95.0

    consume(_batch({("hot.tst", "Avg_CPU"): [5.0] * DAY}), INJECT)
    assert hot() == 5.0

    client = TestClient(service.app)
    assert client.post("/demo/reset").json() == {"restored": DAY}
    assert hot() == 95.0
    assert client.post("/demo/reset").json() == {"restored": 0}  # idempotent


def test_a_cell_injected_twice_is_restored_to_its_real_value(judge):
    consume()
    consume(_batch({("hot.tst", "Avg_CPU"): [5.0] * DAY}), INJECT)
    consume(_batch({("hot.tst", "Avg_CPU"): [7.0] * DAY}), INJECT)

    assert TestClient(service.app).post("/demo/reset").json() == {"restored": DAY}
    assert hot() == 95.0


def test_a_real_batch_records_nothing(judge):
    consume()
    consume(_batch({("hot.tst", "Avg_CPU"): [5.0] * DAY}))  # a real reading, not a demo injection

    assert service.injected == {}
    assert TestClient(service.app).post("/demo/reset").json() == {"restored": 0}


def test_a_batch_that_cannot_be_read_goes_to_the_dead_letter_queue(judge):
    message = consume(b"not,a,cleaned\nbatch,at,all\n")

    assert message.outcome == "reject(requeue=False)"
    assert judge.forecasts == [] and judge.submits == []


def test_startup_loads_the_model_then_consumes_the_subscription(monkeypatch):
    consumed, model = {}, _flat([1.0])

    async def consume_forever(on_message):
        consumed["callback"] = on_message
        await asyncio.Event().wait()  # runs until cancelled, like the real one

    monkeypatch.setattr(service, "load_forecaster", lambda: model)
    monkeypatch.setattr(service.consumer, "consume_forever", consume_forever)
    monkeypatch.setattr(service, "forecaster", None)

    assert not service.health()["model_loaded"]

    async def run():
        async with service.lifespan(service.app):
            await asyncio.sleep(0)  # let the consume task start
            assert service.health()["model_loaded"]
            assert service.forecaster is model
            assert consumed["callback"] is service.on_message

    asyncio.run(run())
    assert service.consume_task.done()


def test_the_alert_text_has_no_scientific_notation(monkeypatch):
    metric = {"metric": "Write/S", "threshold": 12345.6, "breach": {"1h": 0.5}, "forecast": [{"p90": 1.234e7}]}
    entry = {"host": "h", "metrics": [metric], "breaching_metrics": ["Write/S"]}
    monkeypatch.setattr(service, "latest", {**service.latest, "hosts": [entry]})
    text = service.judge_detail("h", ["Write/S"])
    assert "Write/S over 12,346 (" in text and "peaks at 12,340,000)" in text and "e+" not in text


def test_startup_from_the_archive_gives_the_frame_live_feeding_gives():
    step = pd.Timedelta(minutes=15)
    at = lambda i: START + step * i  # noqa: E731
    batches = [  # arrival order: a seed, a row, a replay that starts over, then rows
        ("t1/seed.csv", _batch({("a.tst", "Avg_CPU"): [20.0] * (2 * DAY)})),
        ("t2/row.csv", _batch({("a.tst", "Avg_CPU"): [30.0]}, at(2 * DAY))),
        ("t3/seed.csv", _batch({("a.tst", "Avg_CPU"): [21.0] * (2 * DAY)})),
        ("t4/row.csv", _batch({("a.tst", "Avg_CPU"): [31.0]}, at(2 * DAY))),
    ]
    archive = batches[:3] + [("t3b/inject-hot.csv", _batch({("a.tst", "Avg_CPU"): [5.0] * DAY}))] + batches[3:]
    live = service.forecast.History()
    for _, body in batches:
        live.add_batch(body)

    service.rebuild_history(iter(sorted(archive, reverse=True)))

    pd.testing.assert_frame_equal(service.history.frame, live.frame)
    assert service.history.frame.index[-1] == at(2 * DAY)


def test_startup_reads_back_only_as_far_as_the_history_keeps():
    step = pd.Timedelta(minutes=15)
    old = ("t1/old.csv", _batch({("a.tst", "Avg_CPU"): [1.0] * DAY}))
    seed = ("t2/seed.csv", _batch({("a.tst", "Avg_CPU"): [2.0] * service.forecast.CONTEXT}, START + step * DAY))
    read = []

    def blobs():
        for name, body in (
            ("t3/row.csv", _batch({("a.tst", "Avg_CPU"): [3.0]}, START + step * (DAY + service.forecast.CONTEXT))),
            seed,
            old,
        ):
            read.append(name)
            yield name, body

    service.rebuild_history(blobs())

    assert read == ["t3/row.csv", "t2/seed.csv"] and len(service.history.frame) == service.forecast.CONTEXT


def _wait_burst(n: int = 400) -> list[float]:
    """Avg Wait of 1.0 with a line of 9.0 and 3 of the last 16 readings over it."""
    return [9.0 if i in (10, 20, 390, 392, 394) else 1.0 for i in range(n)]


def test_a_count_based_warning_is_served_but_not_submitted(judge, monkeypatch):
    monkeypatch.setattr(service, "forecaster", _flat([1.0]))
    consume(_batch({("w.tst", "Avg Wait"): _wait_burst()}))

    (sent,) = judge.forecasts
    (host,) = sent["hosts"]
    assert host["will_breach"] and host["breaching_metrics"] == ["Avg Wait"]
    assert host["metrics"][0]["basis"] == "recurrence" and host["metrics"][0]["recent_over"] == 3
    assert judge.submits == [] and service.health()["flagged"] == []


def test_a_count_based_warning_does_not_hide_a_forecast_flag_on_the_same_host(judge, monkeypatch):
    monkeypatch.setattr(service, "forecaster", _flat([1.0, 95.0]))  # columns: Avg Wait, Avg_CPU
    consume(_batch({("w.tst", "Avg Wait"): _wait_burst(), ("w.tst", "Avg_CPU"): [95.0] * 400}))

    (flag,) = judge.submits
    assert flag["host"] == "w.tst" and flag["score"] > 0.99
    assert "Avg_CPU over 80" in flag["detail"] and "Avg Wait" not in flag["detail"]
