import csv
import importlib
import io
import sys
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))

import injection  # noqa: E402

HOSTS = ("a.ldn.domain.net", "b.zur.domain.net")
METRICS = ("Avg_CPU", "LoadAvg", "Avg Queue", "Avg Wait", "Req/S", "Write/S", "BandwPct")
METRICS += ("memUsedGB", "memFreeGB", "pgSwapOutGB")
HEADER = ",".join(["_time", *(f'"{m}: {h}"' for h in HOSTS for m in METRICS)]) + "\n"


def _row(i: int, cpu: float = 40) -> str:
    cells = []
    for h in HOSTS:
        for m in METRICS:
            cells.append(str(cpu + i % 5 if m == "Avg_CPU" else 10 + (i % 3) if h == HOSTS[0] else 1))
    return f"2026-05-01T{i // 4:02d}:{i % 4 * 15:02d}:00Z," + ",".join(cells) + "\n"


def _parse(text: str) -> dict[str, str]:
    header, row = list(csv.reader(io.StringIO(text)))
    return dict(zip(header, row))


def test_spike_is_sized_against_the_hosts_own_range_and_touches_only_that_host():
    history = [_row(i) for i in range(8)]

    text, values, clipped = injection.build(HEADER, history, HOSTS[0], "io-contention")

    row = _parse(text)
    # Only the target host's columns, at the newest replayed bucket.
    assert set(row) == {"_time", *(f"{m}: {HOSTS[0]}" for m in METRICS)}
    assert row["_time"] == "2026-05-01T01:45:00Z"
    # lo 10, hi 12, io-contention is x3 -> 10 + 3 * 2
    assert values == {"Avg Queue": 16.0, "Avg Wait": 16.0, "Write/S": 16.0, "BandwPct": 16.0}
    assert row["Avg Queue: a.ldn.domain.net"] == "16.0"
    # Metrics outside the scenario keep the newest real reading.
    assert row["LoadAvg: a.ldn.domain.net"] == "11"
    assert clipped == []


def test_percent_metrics_are_capped_at_100_and_reported():
    history = [_row(i, cpu=90) for i in range(8)]

    _, values, clipped = injection.build(HEADER, history, HOSTS[0], "batch-load")

    # Batch load is CPU and load only: an I/O metric TranAD put first would make the RCA say disk I/O.
    # lo 10, hi 12, batch-load is x8 -> 10 + 8 * 2
    assert values == {"Avg_CPU": 100.0, "LoadAvg": 26.0}
    assert clipped == ["Avg_CPU"]


def test_memory_pressure_drops_free_memory_to_the_hosts_low():
    _, values, _ = injection.build(HEADER, [_row(i) for i in range(8)], HOSTS[0], "memory-pressure")

    assert values == {"memUsedGB": 18.0, "pgSwapOutGB": 18.0, "memFreeGB": 10.0}


def test_a_host_with_no_readings_cannot_be_sized():
    header = '_time,"Avg_CPU: a.ldn.domain.net"\n'
    with pytest.raises(ValueError, match="no readings"):
        injection.build(header, ["2026-05-01T00:00:00Z,\n"], "a.ldn.domain.net", "batch-load")


def _client(tmp_path, monkeypatch, demo: bool = True, rows: int = 6, seed: int = 4) -> TestClient:
    export = tmp_path / "export.csv"
    export.write_text(HEADER + "".join(_row(i) for i in range(rows)))
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "pending"))
    monkeypatch.setenv("REPLAY_FILE", str(export))
    monkeypatch.setenv("REPLAY_SEED_ROWS", str(seed))
    monkeypatch.setenv("REPLAY_ROWS", "1")
    monkeypatch.setenv("DEMO_MODE", "true" if demo else "false")
    import app

    return TestClient(importlib.reload(app).app)


def _pull_and_ack(client: TestClient) -> dict[str, str]:
    response = client.get("/files/bundle")
    if response.status_code == 404:
        return {}
    with zipfile.ZipFile(io.BytesIO(response.content)) as zf:
        files = {name: zf.read(name).decode() for name in zf.namelist()}
    for name in files:
        client.delete(f"/files/{name}")
    return files


def test_an_injection_is_delivered_alone_on_the_next_pull_then_the_replay_resumes(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    assert list(_pull_and_ack(client)) == ["replay-000000.csv"]

    queued = client.post("/inject", json={"host": HOSTS[0], "scenario": "batch-load"})
    assert queued.status_code == 202
    item = queued.json()
    assert item["status"] == "pending" and item["file"] == f"inject-{item['id']}.csv"

    delivered = _pull_and_ack(client)
    assert list(delivered) == [item["file"]]
    assert _parse(delivered[item["file"]])["_time"] == "2026-05-01T00:45:00Z"  # the newest replayed bucket

    [listed] = client.get("/injections").json()
    assert listed["status"] == "delivered" and listed["bucket"] == "2026-05-01T00:45:00Z"
    assert listed["values"]["Avg_CPU"] > 40 and listed["delivered_at"]

    # The replay carries on from where it was: nothing skipped or repeated.
    assert list(_pull_and_ack(client)) == ["replay-000004.csv"]


def test_an_injection_waits_for_an_unacked_slice(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    assert client.get("/files/bundle").status_code == 200  # seed served, not acked yet
    # Seed written, so the range exists; the injection must not share the seed's pull.
    item = client.post("/inject", json={"host": HOSTS[0], "scenario": "io-contention"}).json()

    assert list(_pull_and_ack(client)) == ["replay-000000.csv"]
    assert list(_pull_and_ack(client)) == [item["file"]]


@pytest.mark.parametrize(
    ("body", "code", "detail"),
    [
        ({"host": "nope.domain.net", "scenario": "batch-load"}, 422, "not a host"),
        ({"host": HOSTS[0], "scenario": "earthquake"}, 422, None),
    ],
)
def test_bad_requests_are_refused(tmp_path, monkeypatch, body, code, detail):
    client = _client(tmp_path, monkeypatch)
    _pull_and_ack(client)

    response = client.post("/inject", json=body)

    assert response.status_code == code
    if detail:
        assert detail in response.json()["detail"]


def test_one_injection_per_host_at_a_time(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    _pull_and_ack(client)
    assert client.post("/inject", json={"host": HOSTS[0], "scenario": "batch-load"}).status_code == 202

    again = client.post("/inject", json={"host": HOSTS[0], "scenario": "batch-load"})

    assert again.status_code == 409 and "already has an injection" in again.json()["detail"]


def test_no_injection_before_the_seed_day_or_after_the_replay_ends(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, rows=5, seed=4)
    early = client.post("/inject", json={"host": HOSTS[0], "scenario": "batch-load"})
    assert early.status_code == 409 and "first day" in early.json()["detail"]

    _pull_and_ack(client)
    _pull_and_ack(client)
    late = client.post("/inject", json={"host": HOSTS[0], "scenario": "batch-load"})
    assert late.status_code == 409 and "finished" in late.json()["detail"]


def test_no_replay_means_nothing_to_inject_into(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "pending"))
    monkeypatch.setenv("REPLAY_FILE", "")
    monkeypatch.setenv("DEMO_MODE", "true")
    import app

    client = TestClient(importlib.reload(app).app)
    assert client.post("/inject", json={"host": HOSTS[0], "scenario": "batch-load"}).status_code == 409


def test_demo_mode_off_hides_the_endpoints(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, demo=False)
    _pull_and_ack(client)

    assert client.post("/inject", json={"host": HOSTS[0], "scenario": "batch-load"}).status_code == 404
    assert client.get("/injections").status_code == 404


def test_a_reset_hides_delivered_injections_and_cancels_queued_ones(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    _pull_and_ack(client)
    delivered = client.post("/inject", json={"host": HOSTS[0], "scenario": "batch-load"}).json()
    _pull_and_ack(client)
    queued = client.post("/inject", json={"host": HOSTS[1], "scenario": "io-contention"}).json()
    assert client.get("/files/bundle").status_code == 200  # written, served, not acked

    assert client.post("/demo/reset").json() == {"hidden": 1, "cancelled": 1}

    assert client.get("/injections").json() == []
    statuses = {i["id"]: i["status"] for i in client.get("/injections", params={"include_reset": True}).json()}
    assert statuses == {delivered["id"]: "reset", queued["id"]: "cancelled"}
    # The unacked injection file is gone, so the replay resumes instead of delivering it.
    assert list(_pull_and_ack(client)) == ["replay-000004.csv"]
    assert client.post("/demo/reset").json() == {"hidden": 0, "cancelled": 0}


def test_reset_is_demo_only(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, demo=False)
    assert client.post("/demo/reset").status_code == 404
