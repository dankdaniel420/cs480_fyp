"""
Settings, read from the environment once at startup and checked immediately.
A bad setting should stop the container at boot, not skew an evaluation later.
"""

import json
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    service_name: str
    environment: str
    log_level: str
    # Unset keeps predictions in memory, which is what the tests use.
    database_url: str | None
    # Unset means no blob storage: no truth, no retraining. The tests inject fakes.
    storage_connection_string: str | None
    clean_container: str  # ingestion_cleaning's archive: the truth comes from here
    models_container: str  # trained bundles and the pointer prediction loads
    default_model_path: str  # the bundle baked into the prediction image, current until a promotion
    # Unset means the subscription isn't consumed (tests, a bare uvicorn run).
    servicebus_subscription: str | None
    jwt_public_keys: dict[str, str]
    # The judge's base URL, for the label check (read only). Unset: labels are reported as unavailable.
    judge_url: str | None

    keep_days: int  # how much clean history is kept in memory: the retrain needs train + holdout
    train_days: int
    holdout_days: int
    refresh_seconds: int  # the clean archive is re-listed at most this often

    # When a retrain is recommended (GET /performance's `retrain`).
    drift_f1_drop: float  # 7d F1 this far under 30d F1
    max_fpr: float  # 7d false-positive rate over this (UBS: 5%)
    min_recall: float  # 7d recall under this


def load_settings() -> Settings:
    settings = Settings(
        service_name="monitoring",
        environment=os.environ.get("ENV", "local"),
        log_level=os.environ.get("LOG_LEVEL", "INFO"),
        database_url=os.environ.get("DATABASE_URL"),
        storage_connection_string=os.environ.get("AZURE_STORAGE_CONNECTION_STRING"),
        clean_container=os.environ.get("BLOB_CONTAINER_NAME", "data-archive"),
        models_container=os.environ.get("MODELS_CONTAINER", "models"),
        default_model_path=os.environ.get("MODEL_PATH", "/app/models/moe_w1_005_Standard_prc_p99_min1_v2_joint.joblib"),
        servicebus_subscription=os.environ.get("SERVICEBUS_SUBSCRIPTION"),
        jwt_public_keys=json.loads(os.environ.get("JWT_PUBLIC_KEYS", "{}")),
        judge_url=os.environ.get("JUDGE_URL"),
        keep_days=int(os.environ.get("MONITORING_KEEP_DAYS", "120")),
        train_days=int(os.environ.get("MONITORING_TRAIN_DAYS", "90")),
        holdout_days=int(os.environ.get("MONITORING_HOLDOUT_DAYS", "7")),
        refresh_seconds=int(os.environ.get("MONITORING_REFRESH_SECONDS", "60")),
        drift_f1_drop=float(os.environ.get("MONITORING_DRIFT_F1_DROP", "0.10")),
        max_fpr=float(os.environ.get("MONITORING_MAX_FPR", "0.05")),
        min_recall=float(os.environ.get("MONITORING_MIN_RECALL", "0.80")),
    )
    _validate(settings)
    return settings


def _validate(settings: Settings) -> None:
    if settings.train_days < 1 or settings.holdout_days < 1:
        raise RuntimeError("MONITORING_TRAIN_DAYS and MONITORING_HOLDOUT_DAYS must be at least 1")
    if settings.keep_days < settings.train_days + settings.holdout_days:
        raise RuntimeError("MONITORING_KEEP_DAYS must cover the train and holdout days")
    if not 0 <= settings.max_fpr <= 1 or not 0 <= settings.min_recall <= 1:
        raise RuntimeError("MONITORING_MAX_FPR and MONITORING_MIN_RECALL are rates between 0 and 1")
    if settings.environment != "local" and not settings.jwt_public_keys:
        raise RuntimeError("JWT_PUBLIC_KEYS must hold at least one key outside ENV=local")


settings = load_settings()
