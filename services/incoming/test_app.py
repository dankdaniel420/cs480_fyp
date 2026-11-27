import importlib
import io
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))


def _client(tmp_path, monkeypatch, rows: int, seed: int, per_pull: int) -> TestClient:
    export = tmp_path / "export.csv"
    export.write_text("_time,Avg_CPU: h\n" + "".join(f"2026-05-01T00:{i:02d}:00Z,{i}\n" for i in range(rows)))
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "pending"))
    monkeypatch.setenv("REPLAY_FILE", str(export))
    monkeypatch.setenv("REPLAY_SEED_ROWS", str(seed))
    monkeypatch.setenv("REPLAY_ROWS", str(per_pull))
    import app

    return TestClient(importlib.reload(app).app)


def _pull(client: TestClient) -> dict[str, str]:
    response = client.get("/files/bundle")
    if response.status_code == 404:
        return {}
    with zipfile.ZipFile(io.BytesIO(response.content)) as zf:
        return {name: zf.read(name).decode() for name in zf.namelist()}


def test_replays_a_seed_then_a_slice_per_acked_pull(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, rows=5, seed=2, per_pull=1)

    first = _pull(client)
    assert list(first) == ["replay-000000.csv"]
    assert first["replay-000000.csv"].splitlines() == ["_time,Avg_CPU: h", "2026-05-01T00:00:00Z,0", "2026-05-01T00:01:00Z,1"]

    # Not acked (ingestion failed): the same slice comes back, nothing skipped.
    assert _pull(client) == first

    # After the seed, one row per acked pull.
    acked = "replay-000000.csv"
    for row in (2, 3, 4):
        client.delete(f"/files/{acked}")
        acked = f"replay-{row:06d}.csv"
        assert _pull(client)[acked].splitlines()[1:] == [f"2026-05-01T00:{row:02d}:00Z,{row}"]
    client.delete(f"/files/{acked}")

    # Exhausted: stops rather than looping or inventing more.
    assert _pull(client) == {}


def test_a_missing_export_serves_only_dropped_files(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "pending"))
    monkeypatch.setenv("REPLAY_FILE", str(tmp_path / "gone.csv"))
    import app

    client = TestClient(importlib.reload(app).app)
    assert "not found; serving only files dropped into" in caplog.text
    assert _pull(client) == {}

    (tmp_path / "pending" / "manual.csv").write_text("_time,Avg_CPU: h\n")
    assert list(_pull(client)) == ["manual.csv"]


def test_acking_a_file_that_is_not_there_is_a_404(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, rows=1, seed=1, per_pull=1)

    response = client.delete("/files/never-served.csv")

    assert response.status_code == 404 and response.json()["detail"] == "File not found"


def test_a_restart_clears_what_the_last_run_left_but_keeps_dropped_files(tmp_path, monkeypatch):
    pending = tmp_path / "pending"
    pending.mkdir()
    (pending / "replay-002702.csv").write_text("")  # cut off mid-write by a stop: empty
    (pending / "inject-abc.csv").write_text("_time\n")
    (pending / ".replay-002703.csv.tmp").write_text("partial")
    (pending / "manual.csv").write_text("_time,Avg_CPU: h\n2026-05-01T00:00:00Z,1\n")

    client = _client(tmp_path, monkeypatch, rows=3, seed=2, per_pull=1)

    assert sorted(p.name for p in pending.iterdir()) == ["manual.csv"]
    # The dropped file goes first, then the replay starts from its first row.
    assert list(_pull(client)) == ["manual.csv"]
    client.delete("/files/manual.csv")
    assert list(_pull(client)) == ["replay-000000.csv"]


def test_a_slice_is_never_visible_half_written(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, rows=3, seed=2, per_pull=1)
    import app

    (tmp_path / "pending" / ".replay-000009.csv.tmp").write_text("partial")
    assert app.pending_files() == []
    assert list(_pull(client)) == ["replay-000000.csv"]
    # The slice was renamed into place: the only temp file left is the planted one.
    assert [p.name for p in (tmp_path / "pending").glob(".*.tmp")] == [".replay-000009.csv.tmp"]


def test_concurrent_writes_of_one_slice_do_not_collide(tmp_path, monkeypatch):
    _client(tmp_path, monkeypatch, rows=3, seed=1, per_pull=1)
    import app

    text = "_time,Avg_CPU: h\n2026-05-01T00:00:00Z,0\n"
    with ThreadPoolExecutor(16) as pool:
        for future in [pool.submit(app._write_slice, "replay-000000.csv", text) for _ in range(200)]:
            future.result()  # raises FileNotFoundError when the temp name is shared

    assert (tmp_path / "pending" / "replay-000000.csv").read_text() == text
    assert [p.name for p in (tmp_path / "pending").iterdir()] == ["replay-000000.csv"]


def test_concurrent_pulls_drop_one_slice_and_advance_the_cursor_once(tmp_path, monkeypatch):
    _client(tmp_path, monkeypatch, rows=5, seed=2, per_pull=1)
    import app

    with ThreadPoolExecutor(8) as pool:
        for future in [pool.submit(app.drop_next_replay_slice) for _ in range(8)]:
            future.result()

    assert app.replay_next == 2
    assert [p.name for p in (tmp_path / "pending").iterdir()] == ["replay-000000.csv"]
