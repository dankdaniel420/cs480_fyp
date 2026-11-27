"""
Detection service: TranAD on every host's newest bucket, in parallel with
prediction and forecasting on the same Service Bus fan-out.

Each cleaned batch extends a day of per-host history; TranAD then scores the
batch's newest bucket on every host it was trained on (tranad.py). A host
whose score goes over its alarm line goes downstream to the judge's
POST /submit, never straight to the frontend, once per episode: not again
until a bucket is back under the line.
"""

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Optional

import httpx
import tranad
from fastapi import FastAPI
from messaging import consumer

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("detection")

JUDGE_URL = os.environ["JUDGE_URL"]  # the judge's /submit, as for prediction and forecasting
MODEL_PATH = os.getenv("MODEL_PATH", "tranad.pt")  # models/tranad/tranad.pt, copied into the image

consume_task: Optional[asyncio.Task] = None
detector: Optional[tranad.Detector] = None
# ponytail: history and alert state live in memory, so a restart rebuilds them
# from the batches that follow (a full window is 2.5 h of feed). Rebuild from
# the blob archive if restarts mid-feed start to matter.
active: set[str] = set()
# Demo injections (batch_id contains "inject-") overwrite real readings: what they replaced, and the hosts they
# flagged, so POST /demo/reset can undo both.
# ponytail: in memory like the history it protects, so a restart forgets both.
injected: dict = {}
injected_hosts: set[str] = set()
latest: dict = {"batch": None, "bucket": None, "scored": 0, "over": []}
# ponytail: every scored bucket per host, for the demo's before/after view (GET /scores). In memory like the
# rest of this state, so a restart empties it. Real and injected (inject-) scores are kept apart, so an
# injection never hides the real score of its bucket; GET /scores merges them, injected winning.
SCORE_BUCKETS = 192  # 2 days on the 15-minute grid
real_scores: dict[str, dict[datetime, dict]] = {}
injected_scores: dict[str, dict[datetime, dict]] = {}


async def submit(client: httpx.AsyncClient, body: dict) -> bool:
    try:
        response = await client.post(JUDGE_URL, json=body)
        response.raise_for_status()
        return True
    except httpx.HTTPError as exc:
        # Not marked as sent, so the next batch tries again while the host is still over.
        logger.warning("Could not send %s to the judge: %s", body["host"], exc)
        return False


def record(batch_id: str, results: list[dict]):
    table = injected_scores if "inject-" in batch_id else real_scores
    for r in results:
        rows = table.setdefault(r["host"], {})
        rows[r["time"]] = {"ratio": r["ratio"]}
        if len(rows) > SCORE_BUCKETS:
            for t in sorted(rows)[: len(rows) - SCORE_BUCKETS]:
                del rows[t]


def drop_injected() -> int:
    """Forget every injected score, so the real view shows again. Returns how many buckets were dropped."""
    dropped = sum(len(rows) for rows in injected_scores.values())
    injected_scores.clear()
    return dropped


async def on_message(message: consumer.Delivery):
    batch_id = str(message.headers.get("batch_id", "unknown"))
    inject = "inject-" in batch_id
    try:
        # CPU-bound: on a worker thread so the Service Bus receiver stays responsive.
        results = await asyncio.to_thread(detector.detect, message.body, injected if inject else None)
    except Exception:
        logger.exception("detection: could not process %s, rejecting", batch_id)
        await message.reject(requeue=False)  # routes to detection subscription's DLQ.
        return

    await message.ack()
    record(batch_id, results)

    by_host = {r["host"]: r for r in results}
    before = set(active)
    send, kept = tranad.alerts({h: r["ratio"] for h, r in by_host.items()}, active)
    active.intersection_update(kept)
    async with httpx.AsyncClient(timeout=30.0) as client:
        for host in send:
            if await submit(client, tranad.submission(by_host[host], batch_id)):
                active.add(host)
    if inject:
        injected_hosts.update(active - before)

    # Last, so /health shows a batch only once its alerts have gone to the judge.
    latest["batch"] = batch_id
    if results:
        over = sorted(h for h, r in by_host.items() if r["ratio"] > 1)
        latest.update(bucket=results[0]["time"].isoformat(), scored=len(results), over=over)
        logger.info("%s: scored %d hosts at %s, %d over the line", batch_id, len(results), latest["bucket"], len(over))


@asynccontextmanager
async def lifespan(app: FastAPI):
    global consume_task, detector
    detector = tranad.Detector(MODEL_PATH)
    print(f"detection: TranAD loaded from {MODEL_PATH}, {len(detector.hosts)} hosts")

    consume_task = asyncio.create_task(consumer.consume_forever(on_message))
    yield
    consume_task.cancel()


app = FastAPI(lifespan=lifespan)


def _utc(t: Optional[datetime]) -> Optional[datetime]:
    return t.replace(tzinfo=timezone.utc) if t is not None and t.tzinfo is None else t


@app.get("/scores/{host}")
def host_scores(host: str, since: Optional[datetime] = None, until: Optional[datetime] = None):
    """A host's recorded buckets, oldest first, optionally between since and until (inclusive)."""
    since, until = _utc(since), _utc(until)
    merged = {t: (s, False) for t, s in real_scores.get(host, {}).items()}
    merged.update({t: (s, True) for t, s in injected_scores.get(host, {}).items()})
    return [
        {
            "time": t.isoformat(),
            "ratio": s["ratio"],
            "score": tranad.judge_score(s["ratio"]),
            "simulated": simulated,
        }
        for t, (s, simulated) in sorted(merged.items())
        if (since is None or t >= since) and (until is None or t <= until)
    ]


@app.post("/demo/reset")
def demo_reset():
    """Undo the demo injections: their cells go back to the readings they overwrote, their flags are cleared,
    and the scores they caused are dropped so /scores shows the real ones again."""
    restored = detector.restore(injected)
    drop_injected()
    hosts = sorted(injected_hosts & active)
    active.difference_update(hosts)
    injected_hosts.clear()
    return {"restored": restored, "hosts": hosts}


@app.get("/health")
def health():
    return {
        "status": "ok",
        "servicebus_connected": consumer.connected(),
        "model_loaded": detector is not None,
        "history_buckets": 0 if detector is None else len(detector.frame),
        "last_batch": latest["batch"],
        "last_bucket": latest["bucket"],
        "scored": latest["scored"],
        "over": latest["over"],
        "flagged": sorted(active),
        "unknown_hosts": [] if detector is None else sorted(detector.unknown),
    }
