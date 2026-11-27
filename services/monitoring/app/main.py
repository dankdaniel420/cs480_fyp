"""
Monitoring service: stores every prediction the prediction service publishes,
scores them against the truth in the clean-data archive, and retrains and
promotes the MoE model on request.

Composition root: logging, routes, and the consumer on the `predictions` topic.
"""

import asyncio
import io
import logging
from contextlib import asynccontextmanager, suppress

import pandas as pd
from fastapi import FastAPI
from messaging import consumer

from app.api import api_router, get_repository
from app.blobs import INJECT_MARKER
from app.config import settings
from app.storage import parse_predictions

logger = logging.getLogger(__name__)


async def on_message(message: consumer.Delivery) -> None:
    """One published predictions batch into the database. A redelivery stores nothing twice."""
    batch_id = str((message.headers or {}).get("batch_id", ""))
    if INJECT_MARKER in batch_id:
        # Demo injection (SCRUM-226): never stored as real predictions. Acked so it isn't redelivered.
        logger.info("Skipping injected predictions batch %s", batch_id)
        await message.ack()
        return
    try:
        frame = parse_predictions(pd.read_csv(io.BytesIO(message.body)))
    except Exception:
        logger.exception("Unreadable predictions batch %s, dead-lettering", message.headers.get("batch_id"))
        await message.reject(requeue=False)
        return
    try:
        added = await asyncio.to_thread(get_repository().add_predictions, frame)
    except Exception:
        # The database may be back by the redelivery; after max deliveries it dead-letters.
        logger.exception("Could not store predictions batch %s, abandoning", message.headers.get("batch_id"))
        await message.reject(requeue=True)
        return
    await message.ack()
    logger.info("Stored %d new prediction(s) from %s", added, message.headers.get("batch_id"))


@asynccontextmanager
async def lifespan(_: FastAPI):
    logger.info(
        "Starting %s (env=%s, storage=%s)",
        settings.service_name,
        settings.environment,
        "postgres" if settings.database_url else "memory",
    )
    task = asyncio.create_task(consumer.consume_forever(on_message)) if settings.servicebus_subscription else None
    yield
    if task:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


def create_app() -> FastAPI:
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s [%(name)s] %(message)s")
    application = FastAPI(
        title="Sentinel model monitoring",
        version="1.0.0",
        summary="Prediction model performance over time, and retraining.",
        lifespan=lifespan,
    )
    application.include_router(api_router)
    return application


app = create_app()
