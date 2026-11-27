"""
Data service: host and metric data for the dashboard.

Composition root only — configuration, logging, middleware, error handling and
routing are assembled here; the behaviour lives in app/domain, app/sources and
app/api.
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routes import api_router
from app.config import settings
from app.core.errors import install_error_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    logger.info(
        "Starting %s (env=%s, container=%s, window=%dh)",
        settings.service_name,
        settings.environment,
        settings.blob_container,
        settings.window_hours,
    )
    yield
    logger.info("Stopping %s", settings.service_name)


def create_app() -> FastAPI:
    configure_logging(settings.service_name, settings.log_level)

    app = FastAPI(
        title="Sentinel data",
        version="1.0.0",
        summary="Host and metric data from the monitored estate.",
        lifespan=lifespan,
    )
    app.add_middleware(RequestContextMiddleware)
    install_error_handlers(app)
    app.include_router(api_router)
    return app


app = create_app()
