"""
Application settings, read from the environment once at import and validated
immediately: a missing blob connection string should stop the container at
boot rather than fail on the first request.
"""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    service_name: str
    environment: str
    log_level: str
    # Where ingestion_cleaning archives its cleaned batches.
    blob_connection_string: str
    blob_container: str = "data-archive"
    blob_refresh_seconds: int = 60
    # How long readings are kept in memory; the default range of a request is DEFAULT_RANGE_HOURS.
    window_hours: int = 168


def load_settings() -> Settings:
    settings = Settings(
        service_name="data",
        environment=os.environ.get("ENV", "local"),
        log_level=os.environ.get("LOG_LEVEL", "INFO"),
        blob_connection_string=os.environ.get("AZURE_STORAGE_CONNECTION_STRING", ""),
        blob_container=os.environ.get("BLOB_CONTAINER_NAME", "data-archive"),
        blob_refresh_seconds=int(os.environ.get("DATA_BLOB_REFRESH_SECONDS", "60")),
        window_hours=int(os.environ.get("DATA_WINDOW_HOURS", "168")),
    )
    _validate(settings)
    return settings


def _validate(settings: Settings) -> None:
    if not settings.blob_connection_string:
        raise RuntimeError("AZURE_STORAGE_CONNECTION_STRING must be set")
    if settings.window_hours < 1:
        raise RuntimeError("DATA_WINDOW_HOURS must be at least 1")
    if settings.blob_refresh_seconds < 0:
        raise RuntimeError("DATA_BLOB_REFRESH_SECONDS must not be negative")


settings = load_settings()
