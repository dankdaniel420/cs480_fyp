import importlib
import io
import json
import sys
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))

START = datetime(2026, 5, 1, tzinfo=timezone.utc)
STEP = timedelta(minutes=15)


def _time(i: int) -> str:
    return (START + i * STEP).isoformat()


def _client(tmp_path, monkeypatch, rows: int = 200, seed: int = 8, demo: bool = True) -> TestClient:
    export = tmp_path / "export.csv"
    export.write_text("_time,Avg_CPU: h\n" + "".join(f"{_time(i)},{i}\n" for i in range(rows)))
    scenarios = tmp_path / "scenarios.json"
    scenarios.write_text(
        json.dumps(
            {
                "scenarios": [
                    {"id": "early", "host": "h", "metric": "Avg_CPU", "onset": _time(20), "threshold": 80, "lead_h": 3.5},
                    {"id": "late", "host": "h", "metric": "Avg_CPU", "onset": _time(100), "threshold": 80, "lead_h": 4},
                ]
            }
        )
    )
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "pending"))
    monkeypatch.setenv("REPLAY_FILE", str(export))
    monkeypatch.setenv("REPLAY_SEED_ROWS", str(seed))
    monkeypatch.setenv("REPLAY_ROWS", "1")
    monkeypatch.setenv("SCENARIOS_FILE", str(scenarios))
    monkeypatch.setenv("DEMO_MODE", "true" if demo else "false")
    import app

    return TestClient(importlib.reload(app).app)


def _pull_and_ack(client: TestClient) -> list[str]:
    response = client.get("/files/bundle")
    with zipfile.ZipFile(io.BytesIO(response.content)) as zf:
        files = {name: zf.read(name).decode() for name in zf.namelist()}
    for name in files:
        client.delete(f"/files/{name}")
    return [line for text in files.values() for line in text.splitlines()[1:]]


def test_only_scenarios_far_enough_ahead_are_offered(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    _pull_and_ack(client)  # seed: buckets 0..7

    listed = client.get("/demo/scenarios").json()

    assert listed["replay_time"] == _time(7)
    # "early" breaches at bucket 20; its 5 h run-up starts at bucket 0, already passed.
    assert [s["id"] for s in listed["upcoming"]] == ["late"]
    assert listed["upcoming"][0]["start_at"] == _time(80) and listed["upcoming"][0]["phase"] == "ahead"
    assert listed["active"] is None
    assert client.post("/demo/scenarios/early/start").status_code == 409


def test_starting_a_scenario_fast_forwards_the_real_rows_then_plays_the_run_up(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    _pull_and_ack(client)

    started = client.post("/demo/scenarios/late/start")
    assert started.status_code == 202

    # One pull: every real row from bucket 8 up to the run-up's start (bucket 80), none skipped.
    rows = _pull_and_ack(client)
    assert rows[0].startswith(_time(8)) and rows[-1].startswith(_time(80)) and len(rows) == 73
    assert client.get("/demo/scenarios").json()["active"]["phase"] == "run-up"
    # Then one bucket per pull again, through the breach.
    assert _pull_and_ack(client) == [f"{_time(81)},81"]
    for _ in range(19):
        _pull_and_ack(client)
    assert client.get("/demo/scenarios").json()["active"]["phase"] == "breached"


def test_unknown_and_too_early_starts_are_refused(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    assert client.post("/demo/scenarios/late/start").status_code == 409  # replay not started
    _pull_and_ack(client)
    assert client.post("/demo/scenarios/nope/start").status_code == 404


def test_scenarios_are_demo_only(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, demo=False)
    assert client.get("/demo/scenarios").status_code == 404
    assert client.post("/demo/scenarios/late/start").status_code == 404


def test_the_committed_list_loads_and_every_onset_parses():
    data = json.loads((Path(__file__).resolve().parent / "scenarios.json").read_text())
    items = data["scenarios"]
    assert len(items) > 100 and len({s["id"] for s in items}) == len(items)
    assert all(datetime.fromisoformat(s["onset"]).tzinfo and s["lead_h"] >= 3 for s in items)
