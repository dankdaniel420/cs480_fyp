"""
RCA service: turns an alert into a root-cause analysis an engineer can act on.

Composition root only. Settings, logging, middleware, errors and routing are
assembled here, plus the loop that polls the judge for confirmed verdicts.
"""

import asyncio
import logging
from contextlib import asynccontextmanager, suppress

import httpx
from fastapi import FastAPI

from app.api import api_router, investigate_and_store, new_confirmed_alerts
from app.config import llm_enabled, settings
from app.core import RequestContextMiddleware, configure_logging, install_error_handlers
from app.schemas import Alert

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    logger.info(
        "Starting %s (env=%s, storage=%s, llm=%s)",
        settings.service_name,
        settings.environment,
        "postgres" if settings.database_url else "memory",
        "on" if llm_enabled() else "off (template path only)",
    )
    poller = asyncio.create_task(_poll_judge()) if settings.judge_poll_seconds else None
    yield
    if poller:
        poller.cancel()
        with suppress(asyncio.CancelledError):
            await poller
    logger.info("Stopping %s", settings.service_name)


async def _poll_judge() -> None:
    """
    Fetch loop: every RCA_POLL_SECONDS, queue confirmed verdicts not yet investigated.

    Fetching and investigating are separate (review #6): a slow LLM call holds up
    only the worker, so the fetch keeps its interval and a burst of verdicts
    can't scroll past the page the judge returns before it is read.
    """
    logger.info("Polling %s/verdicts every %ss", settings.judge_url, settings.judge_poll_seconds)
    queue: asyncio.Queue[Alert] = asyncio.Queue()
    queued: set[str] = set()
    worker = asyncio.create_task(_investigate_queued(queue, queued))
    try:
        with httpx.Client(timeout=settings.http_timeout_seconds) as client:
            while True:
                try:
                    alerts = await asyncio.to_thread(new_confirmed_alerts, client, set(queued))
                    for alert in alerts:
                        queued.add(alert.alert_id)
                        queue.put_nowait(alert)
                    if alerts:
                        logger.info("Queued %d new confirmed verdict(s), %d waiting", len(alerts), queue.qsize())
                except Exception as exc:
                    logger.warning("Judge poll failed: %s", exc)
                await asyncio.sleep(settings.judge_poll_seconds)
    finally:
        worker.cancel()
        with suppress(asyncio.CancelledError):
            await worker


async def _investigate_queued(queue: asyncio.Queue[Alert], queued: set[str]) -> None:
    """Worker: one investigation at a time, off the event loop. A failure skips that alert; the next fetch retries it."""
    while True:
        alert = await queue.get()
        try:
            if await asyncio.to_thread(investigate_and_store, alert):
                logger.info("Stored RCA for %s (verdict %s)", alert.host, alert.alert_id)
        except Exception as exc:
            logger.warning("Investigation of verdict %s failed: %s", alert.alert_id, exc)
        finally:
            queued.discard(alert.alert_id)
            queue.task_done()


def create_app() -> FastAPI:
    # Named `application`, not `app`: the module-level `app` below is what
    # uvicorn loads as `app.main:app`, and reusing the name here shadows it.
    configure_logging(settings.service_name, settings.log_level)

    application = FastAPI(
        title="Sentinel RCA",
        version="1.0.0",
        summary="Root-cause analysis for hosts the judge confirmed.",
        lifespan=lifespan,
    )
    application.add_middleware(RequestContextMiddleware)
    install_error_handlers(application)
    application.include_router(api_router)
    return application


app = create_app()
