"""
Incoming data service — mimics an external data source.

Stands in for whatever real system ingestion_cleaning will eventually
pull from (an API, SFTP export, UBS feed, etc). Ingestion polls
GET /files to see what's available, downloads each one, then calls
DELETE /files/{name} to mark it consumed so it isn't re-pulled next cycle.

Drop test files into ./test_data on the host (mounted to DATA_DIR below)
to simulate new data arriving from the source.

Or set REPLAY_FILE to a real Splunk export: whenever nothing is pending, the
next slice of it is dropped into DATA_DIR as a new file, so each pull delivers
the next rows of real data, the way a live feed would. The first slice is
REPLAY_SEED_ROWS, later ones REPLAY_ROWS.

With DEMO_MODE=true, POST /inject queues a demo incident (injection.py) that
the next pull delivers instead of the next replay slice (SCRUM-226).
"""

import io
import json
import logging
import os
import tempfile
import threading
import uuid
import zipfile
from datetime import datetime, timedelta, timezone
from typing import Literal

import injection
from fastapi import FastAPI, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

logger = logging.getLogger("uvicorn.error")

app = FastAPI()

DATA_DIR = os.getenv("DATA_DIR", "./test_data")
os.makedirs(DATA_DIR, exist_ok=True)

REPLAY_FILE = os.getenv("REPLAY_FILE", "")
# On a 15-minute export: the first pull is one day (96 rows), so the
# dashboard's 24-hour window starts full, then each pull adds one reading, so
# the charts move forward one point per cron tick like a live feed.
REPLAY_SEED_ROWS = int(os.getenv("REPLAY_SEED_ROWS", "96"))
REPLAY_ROWS = int(os.getenv("REPLAY_ROWS", "1"))
# Off unless an environment turns it on: injected data is synthetic.
DEMO_MODE = os.getenv("DEMO_MODE", "false").lower() == "true"

replay_header, replay_rows, replay_next = "", [], 0
if REPLAY_FILE and os.path.isfile(REPLAY_FILE):
    with open(REPLAY_FILE, encoding="utf-8") as f:
        replay_header, *replay_rows = f.read().splitlines(keepends=True)
    logger.info("Replaying %d rows of %s: %d, then %d per pull", len(replay_rows), REPLAY_FILE, REPLAY_SEED_ROWS, REPLAY_ROWS)
elif REPLAY_FILE:
    logger.warning("REPLAY_FILE %s not found; serving only files dropped into %s", REPLAY_FILE, DATA_DIR)


def pending_files():
    """Files waiting to be pulled. A dotfile is a slice still being written (see _write_slice)."""
    return [f for f in os.listdir(DATA_DIR) if not f.startswith(".") and os.path.isfile(os.path.join(DATA_DIR, f))]


def _write_slice(name: str, text: str) -> None:
    """
    Write, then rename into place: a stop mid-write leaves a hidden temp file,
    never an empty or partial slice that ingestion fails on and so never acks,
    which would block every pull after it.
    """
    # A unique temp name per write: two writers of one slice must not share it.
    fd, tmp = tempfile.mkstemp(dir=DATA_DIR, prefix=f".{name}.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(tmp, 0o644)
    os.replace(tmp, os.path.join(DATA_DIR, name))


def clear_stale_slices() -> list[str]:
    """
    Remove what an earlier run wrote but nobody pulled: the replay cursor and
    the injection queue are in memory, so a restart starts both over and those
    files belong to a run that is gone. Files dropped in by hand are kept.
    """
    stale = [
        f
        for f in os.listdir(DATA_DIR)
        if f.startswith((".", "replay-", injection.INJECT_MARKER)) and os.path.isfile(os.path.join(DATA_DIR, f))
    ]
    for f in stale:
        os.remove(os.path.join(DATA_DIR, f))
    if stale:
        logger.info("Removed %d stale slice(s) from an earlier run: %s", len(stale), ", ".join(sorted(stale)))
    return stale


clear_stale_slices()


replay_lock = threading.Lock()  # one slice decision at a time: pulls and demo advances run in threads


# The cursor is in memory on purpose: restarting starts the replay from the
# first row. Local Azurite is on tmpfs, so restarting the stack clears what
# was replayed before and the dashboard starts over with it.
def drop_next_replay_slice():
    """
    Only when nothing is pending: a slice that failed ingestion stays in
    DATA_DIR and is served again, so the cursor never skips unacked rows.
    A queued injection goes first, in a pull of its own, so it lands after the
    bucket it overrides has been ingested.
    """
    with replay_lock:
        _drop_next_replay_slice()


def _drop_next_replay_slice():
    global replay_next
    if pending_files():
        return
    if drop_next_injection() or replay_next >= len(replay_rows):
        return
    size = REPLAY_SEED_ROWS if replay_next == 0 else REPLAY_ROWS
    if fast_forward_to > replay_next + size:
        # A breach scenario was started: every real row up to its run-up in one batch.
        size = fast_forward_to - replay_next
    chunk = replay_rows[replay_next : replay_next + size]
    _write_slice(f"replay-{replay_next:06d}.csv", "".join([replay_header, *chunk]))
    replay_next += len(chunk)


@app.get("/files/bundle")
def get_bundle():
    drop_next_replay_slice()
    files = pending_files()
    if not files:
        raise HTTPException(status_code=404, detail="No files available")

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for filename in files:
            zf.write(os.path.join(DATA_DIR, filename), arcname=filename)
    buffer.seek(0)

    return StreamingResponse(
        buffer, media_type="application/zip", headers={"Content-Disposition": "attachment; filename=batch.zip"}
    )


# To remove the file after ingestion_cleaning has processed it, so it isn't re-pulled next run
@app.delete("/files/{filename}")
def delete_file(filename: str):
    path = os.path.join(DATA_DIR, filename)
    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="File not found")
    os.remove(path)
    for item in injections.values():
        if item["file"] == filename:
            item.update(status="delivered", delivered_at=_now())
    return {"deleted": filename}


# --- Demo injections (SCRUM-226) ---
# ponytail: in memory like the replay cursor, so a restart forgets them along with the replay.
injections: dict[str, dict] = {}


class InjectRequest(BaseModel):
    host: str
    scenario: Literal[tuple(injection.SCENARIOS)]  # type: ignore[valid-type]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _demo_only() -> None:
    if not DEMO_MODE:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")


def drop_next_injection() -> bool:
    """Write the oldest queued injection, sized from what has been replayed so far. True if one was written."""
    queued = [item for item in injections.values() if item["status"] == "pending" and item["bucket"] is None]
    if not queued:
        return False
    item = queued[0]
    history = replay_rows[:replay_next]
    text, values, clipped = injection.build(replay_header, history, item["host"], item["scenario"])
    _write_slice(item["file"], text)
    item.update(bucket=history[-1].split(",", 1)[0].strip('"'), values=values, clipped=clipped)
    return True


@app.post("/inject", status_code=status.HTTP_202_ACCEPTED)
def inject(request: InjectRequest):
    """Queue a demo incident on one host; the next pull delivers it through the real pipeline."""
    _demo_only()
    if not replay_rows:
        raise HTTPException(status.HTTP_409_CONFLICT, "There is no replay to inject into")
    if request.host not in injection.hosts(replay_header):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{request.host} is not a host in the replay")
    if replay_next < min(REPLAY_SEED_ROWS, len(replay_rows)):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "The replay hasn't delivered its first day yet, so there is no range to size a spike from"
        )
    if replay_next >= len(replay_rows):
        raise HTTPException(status.HTTP_409_CONFLICT, "The replay has finished")
    if any(item["host"] == request.host and item["status"] == "pending" for item in injections.values()):
        raise HTTPException(status.HTTP_409_CONFLICT, f"{request.host} already has an injection on its way")
    try:
        injection.build(replay_header, replay_rows[:replay_next], request.host, request.scenario)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc

    item_id = uuid.uuid4().hex
    item = {
        "id": item_id,
        "host": request.host,
        "scenario": request.scenario,
        "status": "pending",
        "file": f"{injection.INJECT_MARKER}{item_id}.csv",
        "requested_at": _now(),
        "delivered_at": None,
        "bucket": None,
        "values": {},
        "clipped": [],
    }
    injections[item_id] = item
    logger.info("Queued injection %s: %s on %s", item_id, request.scenario, request.host)
    return item


@app.get("/injections")
def list_injections(include_reset: bool = False):
    """Newest first. A demo reset hides what it covered unless include_reset is set."""
    _demo_only()
    shown = [item for item in injections.values() if include_reset or item["status"] not in ("reset", "cancelled")]
    return sorted(shown, key=lambda item: item["requested_at"], reverse=True)


# --- Breach scenarios: real breaches Chronos-2 predicted hours ahead -----------------
# scenarios.json is generated offline by ml/forecasting/backtest_breaches.py over the
# real export: each is a breach whose 4 h alert held for 3 h or more before it. Starting
# one fast-forwards the real replay to RUN_UP before it, so the audience watches the
# forecast raise the alert, then the breach land. Forward only: time never goes back.
RUN_UP = timedelta(hours=5)
SCENARIOS_FILE = os.getenv("SCENARIOS_FILE", os.path.join(os.path.dirname(os.path.abspath(__file__)), "scenarios.json"))
scenarios: dict[str, dict] = {}
if os.path.isfile(SCENARIOS_FILE):
    with open(SCENARIOS_FILE, encoding="utf-8") as f:
        scenarios = {item["id"]: item for item in json.load(f)["scenarios"]}
fast_forward_to = 0
active_scenario: str | None = None


def _row_time(row: str) -> datetime:
    return datetime.fromisoformat(row.split(",", 1)[0].strip('"'))


def replay_time() -> datetime | None:
    """The newest bucket handed out so far."""
    return _row_time(replay_rows[replay_next - 1]) if replay_next else None


def _scenario_view(item: dict, now: datetime | None) -> dict:
    onset = datetime.fromisoformat(item["onset"])
    if now is None or now < onset - RUN_UP:
        phase = "ahead"
    elif now < onset:
        phase = "run-up"
    else:
        phase = "breached"
    return {**item, "start_at": (onset - RUN_UP).isoformat(), "phase": phase}


@app.get("/demo/scenarios")
def list_scenarios(limit: int = 5):
    """The replay's time, the scenario under way, and the next ones still far enough ahead to watch."""
    _demo_only()
    now = replay_time()
    ahead = [s for s in scenarios.values() if now is None or datetime.fromisoformat(s["onset"]) - RUN_UP > now]
    ahead.sort(key=lambda s: s["onset"])
    return {
        "replay_time": now.isoformat() if now else None,
        "active": _scenario_view(scenarios[active_scenario], now) if active_scenario else None,
        "upcoming": [_scenario_view(s, now) for s in ahead[: max(1, min(limit, 50))]],
    }


@app.post("/demo/scenarios/{scenario_id}/start", status_code=status.HTTP_202_ACCEPTED)
def start_scenario(scenario_id: str):
    """Fast-forward the real replay to the scenario's run-up; the next pull delivers it."""
    global fast_forward_to, active_scenario
    _demo_only()
    item = scenarios.get(scenario_id)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No scenario {scenario_id}")
    now = replay_time()
    if now is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "The replay hasn't started yet")
    start_at = datetime.fromisoformat(item["onset"]) - RUN_UP
    if start_at <= now:
        raise HTTPException(status.HTTP_409_CONFLICT, "The replay is already past this scenario's run-up; pick a later one")
    fast_forward_to = next((i + 1 for i, row in enumerate(replay_rows) if _row_time(row) >= start_at), len(replay_rows))
    active_scenario = scenario_id
    logger.info("Scenario %s: fast-forward to row %d (%s)", scenario_id, fast_forward_to, start_at.isoformat())
    return _scenario_view(item, now)


@app.post("/demo/reset")
def demo_reset():
    """
    Hide every injection (SCRUM-228). A queued one is cancelled first, its file
    removed if written but not yet pulled, so nothing half-delivered lands later.
    Idempotent: a second call hides nothing more.
    """
    _demo_only()
    hidden = cancelled = 0
    for item in injections.values():
        if item["status"] == "pending":
            # ponytail: a file already pulled but not yet acked can still be archived after this;
            # the next reset hides it. Lock against ingestion if that race starts to matter.
            path = os.path.join(DATA_DIR, item["file"])
            if os.path.isfile(path):
                os.remove(path)
            item.update(status="cancelled")
            cancelled += 1
        elif item["status"] == "delivered":
            item.update(status="reset")
            hidden += 1
    logger.info("Demo reset: %d injections hidden, %d cancelled", hidden, cancelled)
    return {"hidden": hidden, "cancelled": cancelled}
