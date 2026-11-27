"""Prediction service: scores cleaned telemetry with the MoE model (ml/pyod/moe.py).

Consumes cleaned batches from its subscription and scores each host's new buckets.
Each flagged host's newest bucket goes to the judge. Every scored bucket, flagged or
not, is archived to blob and published to the `predictions` topic, where the
monitoring service evaluates it.

The model is the promoted one in the `models` container (moe/current.json) when
there is one, else the bundle baked into the image; a promotion is picked up on
the next batch.
"""

import asyncio
import io
import json
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

import httpx
import joblib
import moe
import pandas as pd
from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError
from azure.storage.blob import BlobServiceClient
from fastapi import FastAPI
from messaging import consumer, publisher

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("prediction")

MODEL_PATH = os.getenv("MODEL_PATH", "/app/models/moe_w1_005_Standard_prc_p99_min1_v2_joint.joblib")
STATE_PATH = os.getenv("STATE_PATH", "/app/state/state.json")
JUDGE_URL = os.getenv("JUDGE_URL", "http://judge:8000/submit")
PREDICTIONS_TOPIC = os.getenv("PREDICTIONS_TOPIC", "predictions")
PREDICTIONS_CONTAINER = os.getenv("PREDICTIONS_CONTAINER", "predictions")
MODELS_CONTAINER = os.getenv("MODELS_CONTAINER", "models")
POINTER_BLOB = "moe/current.json"
COLUMNS = ["time", "host", "model_version", *moe.STATUSES, "flagged", "score"]

consume_task: Optional[asyncio.Task] = None
bundle: Optional[dict] = None
# host -> the last bucket scored and moe's carry-over (last readings, swap streak).
state: dict[str, dict] = {}


def blob_service() -> BlobServiceClient:
    return BlobServiceClient.from_connection_string(os.environ["AZURE_STORAGE_CONNECTION_STRING"])


def load_state(path: str) -> dict[str, dict]:
    file = Path(path)
    return json.loads(file.read_text()) if file.is_file() else {}


def save_state(path: str) -> None:
    file = Path(path)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps(state))


def refresh_model() -> None:
    """Swap in the promoted model if it isn't the one loaded. No pointer keeps the current one."""
    global bundle
    service = blob_service()
    try:
        pointer = json.loads(service.get_blob_client(MODELS_CONTAINER, POINTER_BLOB).download_blob().readall())
    except ResourceNotFoundError:
        return
    if bundle is not None and bundle["version"] == pointer["version"]:
        return
    data = service.get_blob_client(MODELS_CONTAINER, pointer["blob"]).download_blob().readall()
    loaded = joblib.load(io.BytesIO(data))
    loaded["version"] = pointer["version"]
    bundle = loaded
    logger.info("prediction: loaded promoted model %s", pointer["version"])


def score_batch(body: bytes) -> pd.DataFrame:
    """
    CPU-bound: runs on a worker thread so the Service Bus receiver stays responsive.
    Scores each known host's buckets newer than the last it scored, one row per bucket.
    """
    rows = pd.read_csv(io.BytesIO(body))
    missing = {"event_time", "host_id", "metric_name", "value"} - set(rows.columns)
    if missing:
        raise ValueError(f"Cleaned batch is missing columns: {sorted(missing)}")
    rows["event_time"] = pd.to_datetime(rows["event_time"], utc=True)
    rows["value"] = pd.to_numeric(rows["value"], errors="coerce")
    wide = rows.dropna(subset=["value"]).pivot_table(
        index=["host_id", "event_time"], columns="metric_name", values="value", aggfunc="mean"
    )

    scored = []
    for host, readings in wide.groupby(level="host_id"):
        if host not in bundle["scaler"]:
            # The experts are per host: a host the model wasn't trained on waits for a retrain.
            logger.info("prediction: no model for %s, skipped", host)
            continue
        readings = readings.droplevel("host_id")
        previous = state.get(host)
        if previous is not None:
            readings = readings[readings.index > pd.Timestamp(previous["time"])]
        if readings.empty:
            continue
        features, carry = moe.host_features(readings, host, previous or moe.seed_state(bundle, host))
        state[host] = {**carry, "time": readings.index.max().isoformat()}
        result = moe.score(bundle, host, features).rename_axis("time").reset_index()
        scored.append(result.assign(host=host, model_version=bundle["version"]))
    save_state(STATE_PATH)
    return pd.concat(scored, ignore_index=True)[COLUMNS] if scored else pd.DataFrame(columns=COLUMNS)


def publish_predictions(scored: pd.DataFrame, batch_id: str) -> None:
    """Archive the batch's predictions and hand monitoring the claim check, as ingestion does for data."""
    container = blob_service().get_container_client(PREDICTIONS_CONTAINER)
    try:
        container.create_container()
    except ResourceExistsError:
        pass
    container.upload_blob(batch_id, scored.to_csv(index=False), overwrite=True)
    publisher.publish(PREDICTIONS_CONTAINER, batch_id, topic=PREDICTIONS_TOPIC, conn=os.getenv("SERVICEBUS_PUBLISH_CONN_STR"))


async def submit_flag(client: httpx.AsyncClient, row: pd.Series, batch_id: str) -> None:
    """POST one flagged host's newest bucket to the judge service."""
    fired = [name for name in moe.STATUSES if row[name]]
    payload = {
        "host": str(row["host"]),
        "source_service": "prediction",
        "source_id": f"{batch_id}:{row['host']}"[:128],
        # The highest expert's anomaly probability. The judge confirms at
        # JUDGE_CONFIRM_THRESHOLD (0.8); under that the verdict is inconclusive.
        "score": round(float(row["score"]), 4),
        "observed_at": row["time"].isoformat(),
        "detail": f"MoE flagged the {row['time']:%Y-%m-%d %H:%M} UTC bucket. Experts that fired: {', '.join(fired)}.",
    }
    try:
        response = await client.post(JUDGE_URL, json=payload)
        response.raise_for_status()
        logger.info("judge accepted flag: %s", payload)
    except httpx.HTTPError as error:
        logger.warning("judge submit failed for %s: %s", row["host"], error)


async def on_message(message: consumer.Delivery):
    batch_id = str((message.headers or {}).get("batch_id", "unknown"))
    try:
        await asyncio.to_thread(refresh_model)
    except Exception:
        logger.exception("prediction: could not check for a promoted model, keeping %s", bundle and bundle["version"])
    if bundle is None:  # no model at all: drop the batch rather than dead-letter it
        await message.ack()
        return
    try:
        scored = await asyncio.to_thread(score_batch, message.body)
    except Exception:
        logger.exception("prediction: error processing %s, rejecting", batch_id)
        await message.reject(requeue=False)  # routes to the prediction subscription's DLQ
        return

    await message.ack()
    if scored.empty:
        return

    try:
        await asyncio.to_thread(publish_predictions, scored, batch_id)
    except Exception:
        # Monitoring misses this batch; the judge path below still runs.
        logger.exception("prediction: could not publish predictions for %s", batch_id)

    # ponytail: no alert state, so a host that stays flagged gets a new verdict
    # every batch. Alert once per episode, as forecasting does, if that gets noisy.
    newest = scored.sort_values("time").groupby("host").tail(1)
    async with httpx.AsyncClient(timeout=10.0) as client:
        for _, row in newest[newest["flagged"]].iterrows():
            await submit_flag(client, row, batch_id)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global consume_task, bundle, state
    # A missing bundle shouldn't take the service down; a promoted one may still load.
    if os.path.isfile(MODEL_PATH):
        bundle = moe.load(MODEL_PATH)
    else:
        logger.warning("prediction: no model at %s", MODEL_PATH)
    state = load_state(STATE_PATH)

    consume_task = asyncio.create_task(consumer.consume_forever(on_message))
    logger.info("prediction: consuming messages (model=%s)", bundle and bundle["version"])
    yield
    consume_task.cancel()


app = FastAPI(lifespan=lifespan)


@app.get("/health")
def health():
    return {
        "status": "ok",
        "servicebus_connected": consumer.connected(),
        "model_loaded": bundle is not None,
        "model_version": bundle and bundle["version"],
        "hosts": {host: {"last_scored": carry["time"]} for host, carry in list(state.items())},
    }
