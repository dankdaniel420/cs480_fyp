"""
Forecasting service: Chronos-2 on every host's metrics, in parallel with
detection and prediction on the same Service Bus fan-out.

Each cleaned batch extends the per-(host, metric) history; Chronos-2 then
forecasts the next 12 hours of every series, and forecast.py adds the chance of
a sustained breach for the metrics the pipeline defines one on. Everything goes
downstream to the judge, never straight to the frontend:
- every host's forecast, every batch, to POST /forecasts, where the judge
  holds each host's newest and serves it to the frontend (storing every
  forecast is a future feature);
- a host whose highest breach chance reaches FLAG_SCORE, to POST /submit, once
  per episode: not again until it has dropped back below.
"""

import asyncio
import io
import logging
import os
import time
from contextlib import asynccontextmanager
from typing import Optional

import forecast
import httpx
import numpy as np
import pandas as pd
from fastapi import FastAPI
from messaging import consumer

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("forecasting")

JUDGE_URL = os.environ["JUDGE_URL"]  # the judge's /submit, as for detection and prediction
JUDGE_FORECASTS_URL = os.environ["JUDGE_FORECASTS_URL"]  # the judge's /forecasts
MODEL_ID = os.getenv("MODEL_ID", "amazon/chronos-2")
MODEL_REVISION = os.getenv("MODEL_REVISION")  # pinned in the image; unset means the latest
# Which horizon's breach chance decides a host's call and goes to the judge.
# 4 h: early enough to act on.
ALERT_HORIZON_H = int(os.getenv("ALERT_HORIZON_H", "4"))
# Only hosts this likely to breach go to the judge; each one becomes a verdict
# for a person to act on, so the rest stay out of the queue.
FLAG_SCORE = float(os.getenv("FLAG_SCORE", "0.5"))
if ALERT_HORIZON_H not in forecast.HORIZONS_H:
    raise RuntimeError(f"ALERT_HORIZON_H must be one of {forecast.HORIZONS_H}")

consume_task: Optional[asyncio.Task] = None
forecaster = None
ARCHIVE_CONTAINER = os.getenv("BLOB_CONTAINER_NAME", "data-archive")
# ponytail: history lives in memory and is rebuilt from the blob archive at startup (rebuild_history);
# alert state is not, so a restart may alert a still-breaching host once more.
history = forecast.History()
active: set[str] = set()
# Demo injections (batch_id contains "inject-") overwrite real readings: what they replaced, so
# POST /demo/reset can put it back.
# ponytail: in memory like the history it protects, so a restart forgets both.
injected: dict = {}
latest: dict = {"batch": None, "origin": None, "seconds": None, "series": 0, "hosts": [], "history_h": None}


def load_forecaster():  # pragma: no cover - needs torch and the weights; the e2e job runs it
    """Chronos-2 on the CPU, as a (series, T) -> (series, steps, 9) function. Imported here so tests never need torch."""
    import torch
    from chronos import Chronos2Pipeline
    from huggingface_hub import snapshot_download

    # In the image this resolves the baked-in copy (HF_HUB_OFFLINE); elsewhere it downloads.
    pipeline = Chronos2Pipeline.from_pretrained(snapshot_download(MODEL_ID, revision=MODEL_REVISION), device_map="cpu")

    def forecast_fn(contexts: np.ndarray) -> np.ndarray:
        q, _ = pipeline.predict_quantiles(
            contexts[:, None, :],
            prediction_length=forecast.FORECAST_STEPS,
            quantile_levels=forecast.DECILES,
            batch_size=256,
        )
        return torch.stack(q)[:, 0].float().numpy()

    return forecast_fn


def rebuild_history(blobs) -> None:
    """
    Refill the history from the archive after a restart. blobs: (name, body) newest first, as
    consumer.archived_newest_first gives them. Reads back only as far as the history keeps (CONTEXT
    distinct buckets), skips demo injections, then folds the batches in oldest first, as they arrived.
    """
    start = time.perf_counter()
    bodies, buckets = [], set()
    for name, body in blobs:
        if "inject-" in name:
            continue
        bodies.append(body)
        buckets.update(pd.read_csv(io.BytesIO(body), usecols=["event_time"])["event_time"])
        if len(buckets) >= forecast.CONTEXT:
            break
    for body in reversed(bodies):
        history.add_batch(body)
    logger.info(
        "forecasting: rebuilt %d batches, %.0f h of history in %.1f s",
        len(bodies),
        len(history.frame) / forecast.STEPS_PER_HOUR,
        time.perf_counter() - start,
    )


def forecast_batch(body: bytes, batch_id: str) -> dict[str, tuple[float, list[str]]] | None:
    """
    CPU-bound: runs on a worker thread so the Service Bus receiver stays responsive.
    Returns host scores, or None when no series has a day of history yet.
    """
    history.add_batch(body, injected if "inject-" in batch_id else None)
    start = time.perf_counter()
    forecasts = forecast.forecast_all(history, forecaster)
    if not forecasts:
        return None
    origin = history.frame.index[-1]
    hosts = forecast.report(forecasts, origin, ALERT_HORIZON_H, FLAG_SCORE)
    series = sum(len(m) for m in forecasts.values())
    latest.update(
        batch=batch_id,
        origin=origin.isoformat(),
        seconds=round(time.perf_counter() - start, 2),
        series=series,
        hosts=hosts,
        history_h=len(history.frame) / forecast.STEPS_PER_HOUR,
    )
    logger.info("%s: forecast %d series on %d hosts in %.1f s", batch_id, series, len(hosts), latest["seconds"])
    # Alerts read the forecast's own chance: a warning that comes from the recurrence table is shown and recorded
    # (it is in the report above) but sends no verdict, and cannot hide a later forecast flag on the same host.
    return forecast.host_scores(forecasts, ALERT_HORIZON_H, "forecast_breach")


async def send_forecasts(client: httpx.AsyncClient, batch_id: str) -> None:
    """
    Send this batch's forecasts to the judge, which serves each host's newest.
    One try: if it fails, the next batch's forecasts replace these anyway.
    """
    payload = {
        "source_id": batch_id[:128],
        "origin": latest["origin"],
        "horizon_h": ALERT_HORIZON_H,
        "flag_score": FLAG_SCORE,
        "hosts": latest["hosts"],
        "history_h": latest["history_h"],
    }
    try:
        response = await client.post(JUDGE_FORECASTS_URL, json=payload)
        response.raise_for_status()
    except httpx.HTTPError as exc:
        logger.warning("Could not send %s's forecasts to the judge: %s", batch_id, exc)


def judge_detail(host: str, metrics: list[str]) -> str:
    """Why the host was flagged, from the same report the judge serves. `metrics`: the ones the forecast flagged."""
    entry = next(h for h in latest["hosts"] if h["host"] == host)
    parts = []
    for m in entry["metrics"]:
        if m["metric"] in metrics:
            chances = ", ".join(f"{h} {p:.0%}" for h, p in m["breach"].items())
            peak = forecast.readable(max(step["p90"] for step in m["forecast"]))
            line = forecast.readable(m["threshold"])
            parts.append(f"{m['metric']} over {line} ({chances}; forecast 90th pct peaks at {peak})")
    hours = len(history.frame) / forecast.STEPS_PER_HOUR
    return (
        f"Chronos-2 forecasts a sustained breach within {ALERT_HORIZON_H} h: "
        + "; ".join(parts)
        + f". {hours:.0f} h of history."
    )[:1000]


async def submit(client: httpx.AsyncClient, host: str, score: float, metrics: list[str], batch_id: str) -> bool:
    try:
        response = await client.post(
            JUDGE_URL,
            json={
                "host": host,
                "source_service": "forecasting",
                "source_id": batch_id[:128],
                "score": round(score, 4),
                # The newest bucket the forecast starts from.
                "observed_at": latest["origin"],
                "detail": judge_detail(host, metrics),
            },
        )
        response.raise_for_status()
        return True
    except httpx.HTTPError as exc:
        # Not marked as sent, so the next batch tries again.
        logger.warning("Could not send %s to the judge: %s", host, exc)
        return False


async def on_message(message: consumer.Delivery):
    batch_id = str(message.headers.get("batch_id", "unknown"))
    try:
        scores = await asyncio.to_thread(forecast_batch, message.body, batch_id)
    except Exception:
        logger.exception("forecasting: could not process %s, rejecting", batch_id)
        await message.reject(requeue=False)  # routes to the forecasting subscription's DLQ
        return

    await message.ack()

    async with httpx.AsyncClient(timeout=30.0) as client:
        if scores is not None:
            await send_forecasts(client, batch_id)
        send, over = forecast.alerts({host: s for host, (s, _) in (scores or {}).items()}, active, FLAG_SCORE)
        active.intersection_update(over)  # dropped back below the line: may alert again
        for host in send:
            if await submit(client, host, scores[host][0], scores[host][1], batch_id):
                active.add(host)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global consume_task, forecaster
    start = time.perf_counter()
    forecaster = await asyncio.to_thread(load_forecaster)
    print(f"forecasting: {MODEL_ID} loaded in {time.perf_counter() - start:.1f} s")

    try:
        await asyncio.to_thread(lambda: rebuild_history(consumer.archived_newest_first(ARCHIVE_CONTAINER)))
    except Exception:
        logger.exception("forecasting: could not rebuild the history from the archive; it starts empty")

    consume_task = asyncio.create_task(consumer.consume_forever(on_message))
    yield
    consume_task.cancel()


app = FastAPI(lifespan=lifespan)


@app.post("/demo/reset")
def demo_reset():
    """Undo the demo injections: their cells go back to the readings they overwrote."""
    return {"restored": history.restore(injected)}


@app.get("/health")
def health():
    return {
        "status": "ok",
        "servicebus_connected": consumer.connected(),
        "model_loaded": forecaster is not None,
        "hosts": len(history.hosts),
        "history_hours": len(history.frame) / forecast.STEPS_PER_HOUR,
        "last_batch": latest["batch"],
        "last_forecast_seconds": latest["seconds"],
        "series": latest["series"],
        "flagged": sorted(active),
    }
