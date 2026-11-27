"""The one source: the cleaned batches ingestion_cleaning archives to blob storage."""

import logging

from azure.storage.blob import BlobServiceClient

from app.config import settings
from app.sources.base import MetricsSource
from app.sources.blob import BlobMetricsSource

logger = logging.getLogger(__name__)

__all__ = ["BlobMetricsSource", "MetricsSource", "build_source"]


def build_source() -> MetricsSource:
    container = BlobServiceClient.from_connection_string(settings.blob_connection_string).get_container_client(
        settings.blob_container
    )
    logger.info("Reading cleaned batches from blob container %s", settings.blob_container)
    return BlobMetricsSource(
        container_client=container,
        window_hours=settings.window_hours,
        refresh_seconds=settings.blob_refresh_seconds,
    )
