"""
Judge service: turns a detection or prediction signal on a host into a verdict
an ops engineer can act on.

Composition root only — configuration, logging, middleware, error handling and
routing are assembled here; the behaviour lives in app/domain, app/repositories
and app/api.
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
        "Starting %s (env=%s, storage=%s)",
        settings.service_name,
        settings.environment,
        "postgres" if settings.database_url else "memory",
    )
    yield
    logger.info("Stopping %s", settings.service_name)


def create_app() -> FastAPI:
    configure_logging(settings.service_name, settings.log_level)

    app = FastAPI(
        title="Sentinel judge",
        version="1.0.0",
        summary="Verdicts on hosts flagged by detection and prediction.",
        lifespan=lifespan,
    )
    app.add_middleware(RequestContextMiddleware)
    install_error_handlers(app)
    app.include_router(api_router)
    return app


app = create_app()
