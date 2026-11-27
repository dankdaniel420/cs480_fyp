"""
HTTP layer: wiring and routes. Reads are open to the gateway (which checks
models:view); retrain and promote verify the caller's token for models:retrain.

Tests override the get_* providers here, in one place.
"""

import threading
from functools import lru_cache
from typing import Annotated

import jwt
import pandas as pd
from azure.storage.blob import BlobServiceClient
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from messaging import consumer
from pydantic import BaseModel, Field

from app import evaluate, labels, retrain
from app.blobs import CleanData, ModelStore
from app.config import settings
from app.security import RETRAIN_PERMISSION, Actor, verify_access_token
from app.storage import Repository, build_repository


@lru_cache(maxsize=1)
def get_repository() -> Repository:
    return build_repository()


def _container(name: str):
    if not settings.storage_connection_string:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Blob storage is not configured")
    return BlobServiceClient.from_connection_string(settings.storage_connection_string).get_container_client(name)


@lru_cache(maxsize=1)
def get_clean_data() -> CleanData:
    return CleanData(_container(settings.clean_container), settings.keep_days, settings.refresh_seconds)


@lru_cache(maxsize=1)
def get_model_store() -> ModelStore:
    return ModelStore(_container(settings.models_container), settings.default_model_path)


_bearer = HTTPBearer(auto_error=False)


def retrainer(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]) -> Actor:
    if credentials is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "A signed-in user's access token is required")
    try:
        actor = verify_access_token(credentials.credentials, settings.jwt_public_keys)
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired access token") from exc
    if RETRAIN_PERMISSION not in actor.permissions:
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"Missing required permission: {RETRAIN_PERMISSION}")
    return actor


RepositoryDep = Annotated[Repository, Depends(get_repository)]
CleanDataDep = Annotated[CleanData, Depends(get_clean_data)]
ModelStoreDep = Annotated[ModelStore, Depends(get_model_store)]
RetrainerDep = Annotated[Actor, Depends(retrainer)]

api_router = APIRouter()


@api_router.get("/health", tags=["health"])
def health() -> dict:
    return {"status": "ok", "servicebus_connected": consumer.connected()}


@api_router.get("/health/ready", tags=["health"])
def ready(repository: RepositoryDep) -> dict:
    if not repository.healthy():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Monitoring storage is not reachable")
    return {"status": "ready"}


# Truth is recomputed only when new clean data lands; the page polls far more often.
_truth_cache: dict = {}


def _truth(clean: CleanData, as_of: pd.Timestamp) -> pd.DataFrame:
    if _truth_cache.get("as_of") != as_of:
        _truth_cache.update(as_of=as_of, truth=evaluate.truth(clean.readings()))
    return _truth_cache["truth"]


def _targets() -> dict:
    """The lines the page draws: the same ones the retrain advice uses."""
    return {"max_fpr": settings.max_fpr, "min_recall": settings.min_recall}


@api_router.get("/performance", tags=["monitoring"])
def performance(repository: RepositoryDep, clean: CleanDataDep, models: ModelStoreDep, version: str | None = None) -> dict:
    """
    How a model (default: the one prediction serves) did over the last 24h, 7d and 30d
    of data, a daily series for the trend, and whether a retrain is recommended.
    """
    version = version or models.current_version()
    as_of = clean.newest()
    if as_of is None:
        return {
            "as_of": None,
            "model_version": version,
            "windows": None,
            "retrain": {"recommended": False, "reasons": []},
            "targets": _targets(),
        }
    predictions = repository.predictions(version, since=as_of - evaluate.WINDOWS["30d"])
    report = evaluate.report(evaluate.join(predictions, _truth(clean, as_of)), as_of)
    windows = report["windows"]
    advice = evaluate.recommend(
        windows, drift_f1_drop=settings.drift_f1_drop, max_fpr=settings.max_fpr, min_recall=settings.min_recall
    )
    return {"as_of": as_of, "model_version": version, **report, "retrain": advice, "targets": _targets()}


# The label check is rescored only when new clean data or a changed set of labels arrives.
_labelled_cache: dict = {}


@api_router.get("/performance/labelled", tags=["monitoring"])
def performance_labelled(clean: CleanDataDep, models: ModelStoreDep) -> dict:
    """The serving model against the incidents operators labelled, or {"available": false} if the judge can't be read."""
    rows = labels.fetch_or_none(settings.judge_url)
    as_of = clean.newest()
    if rows is None or as_of is None:
        return {"available": False}
    bundle = models.current()
    key = (bundle["version"], as_of, tuple((r["incident_id"], r["label"], r["labelled_at"]) for r in rows))
    if _labelled_cache.get("key") != key:
        _labelled_cache.update(key=key, body=labels.check(bundle, clean.readings(), rows))
    return {"available": True, "model_version": bundle["version"], "as_of": as_of, **_labelled_cache["body"]}


@api_router.get("/models", tags=["monitoring"])
def models_list(repository: RepositoryDep, models: ModelStoreDep) -> dict:
    current = models.current_version()
    versions = repository.versions()
    if all(v["version"] != current for v in versions):  # the image's bundle, before any promotion
        versions.insert(0, {"version": current, "status": "current"})
    # The gate's call on each scored version, so the browser shows the rule the server enforces.
    versions = [{**v, **evaluate.promote_verdict(v["holdout"], settings.max_fpr)} if v.get("holdout") else v for v in versions]
    return {"current": current, "versions": versions}


IMPACT_SPAN = pd.Timedelta(days=7)


@api_router.get("/models/{version}/impact", tags=["monitoring"])
def model_impact(version: str, repository: RepositoryDep, clean: CleanDataDep) -> dict:
    """
    What promoting a version did. The boundary is the first bucket it scored, in data time. Before is the model it
    replaced over the 7 days of data up to the boundary; after is this version over the 7 days from it. Both are
    scored against the rule labels; the label check recorded at training time comes beside them.
    """
    row = repository.get_version(version)
    if row is None or row.get("promoted_at") is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{version} was never promoted")
    # The model it replaced: the last one promoted before this, else the one this was scored against.
    earlier = [v for v in repository.versions() if v.get("promoted_at") and v["promoted_at"] < row["promoted_at"]]
    previous = (
        max(earlier, key=lambda v: v["promoted_at"])["version"]
        if earlier
        else (row.get("holdout") or {}).get("current", {}).get("version")
    )
    labelled = (row.get("holdout") or {}).get("labelled")
    first = repository.first_prediction(version)
    if first is None:
        return {"version": version, "previous": previous, "boundary": None, "labelled": labelled, "before": None, "after": None}
    boundary = pd.Timestamp(first)
    as_of = clean.newest()
    actual = _truth(clean, as_of) if as_of is not None else evaluate.truth({})

    def side(name: str | None, start: pd.Timestamp, end: pd.Timestamp) -> dict:
        rows = repository.predictions(name or "", since=start)  # no previous model: a version name nothing has, so no rows
        rows = rows[rows["time"] < end]
        return {"version": name, "from": start, "to": end, **evaluate.summary(evaluate.join(rows, actual))}

    before = side(previous, boundary - IMPACT_SPAN, boundary)
    after = {
        **side(version, boundary, boundary + IMPACT_SPAN),
        "complete": as_of is not None and as_of >= boundary + IMPACT_SPAN,
    }
    return {
        "version": version,
        "previous": previous,
        "boundary": boundary,
        "labelled": labelled,
        "before": before,
        "after": after,
    }


_retraining = threading.Lock()


@api_router.post("/models/retrain", tags=["monitoring"], status_code=status.HTTP_202_ACCEPTED)
def start_retrain(actor: RetrainerDep, repository: RepositoryDep, clean: CleanDataDep, models: ModelStoreDep) -> dict:
    """Start training a candidate in the background; GET /models shows when it's done."""
    if not _retraining.acquire(blocking=False):
        raise HTTPException(status.HTTP_409_CONFLICT, "A retrain is already running")
    version = retrain.new_version()

    def work() -> None:
        try:
            retrain.run(version, clean, models, repository, settings)
        finally:
            _retraining.release()

    threading.Thread(target=work, name=f"retrain-{version}", daemon=True).start()
    return {"version": version, "status": "training", "requested_by": actor.name}


class PromoteRequest(BaseModel):
    reason: str | None = Field(None, max_length=evaluate.REASON_MAX)


@api_router.post("/models/{version}/promote", tags=["monitoring"])
def promote(
    version: str, actor: RetrainerDep, repository: RepositoryDep, models: ModelStoreDep, body: PromoteRequest | None = None
) -> dict:
    """Promote a candidate. One the gate calls Worse is refused (409, with the reasons) unless a reason comes with it."""
    try:
        return retrain.promote(version, actor.name, models, repository, settings.max_fpr, body.reason if body else None)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"No model version {version}") from exc
    except retrain.PromotionError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
