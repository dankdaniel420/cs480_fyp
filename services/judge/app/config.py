"""
Application settings, read from the environment once at import and validated
immediately: a bad threshold or an unusable DSN should stop the container at
boot, not surface as wrong verdicts hours later.
"""

import json
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    service_name: str
    environment: str
    log_level: str
    database_url: str | None
    # Seeds policy v1 when judge_policy is empty; ignored after that.
    confirm_threshold: float
    max_page_size: int
    # An incident with no flags for this long resolves itself; the next flag opens a new one.
    incident_quiet_minutes: int
    # The gateway's ES256 public keys, by key id. Public only: the judge can
    # verify a user's token but never mint one.
    jwt_public_keys: dict[str, str]


def load_settings() -> Settings:
    settings = Settings(
        service_name="judge",
        environment=os.environ.get("ENV", "local"),
        log_level=os.environ.get("LOG_LEVEL", "INFO"),
        # Optional: unset means verdicts are held in memory, which is what the
        # tests and a bare `uvicorn` run use.
        database_url=os.environ.get("DATABASE_URL"),
        confirm_threshold=float(os.environ.get("JUDGE_CONFIRM_THRESHOLD", "0.8")),
        max_page_size=int(os.environ.get("JUDGE_MAX_PAGE_SIZE", "500")),
        # Two of the models' 15-minute cadences.
        incident_quiet_minutes=int(os.environ.get("JUDGE_INCIDENT_QUIET_MINUTES", "30")),
        # Required, like the gateway's: no keys means no user can be verified,
        # so fail at boot rather than 401 every write later.
        jwt_public_keys=json.loads(os.environ["JWT_PUBLIC_KEYS"]),
    )
    _validate(settings)
    return settings


def _validate(settings: Settings) -> None:
    # Exclusive at both ends: 0 confirms everything and 1 confirms nothing.
    if not 0.0 < settings.confirm_threshold < 1.0:
        raise RuntimeError(f"JUDGE_CONFIRM_THRESHOLD must be between 0 and 1, exclusive (got {settings.confirm_threshold})")
    if settings.max_page_size < 1:
        raise RuntimeError("JUDGE_MAX_PAGE_SIZE must be at least 1")
    if settings.incident_quiet_minutes < 1:
        raise RuntimeError("JUDGE_INCIDENT_QUIET_MINUTES must be at least 1")
    if not settings.jwt_public_keys:
        raise RuntimeError("JWT_PUBLIC_KEYS must hold at least one key")


settings = load_settings()
