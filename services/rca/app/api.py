"""
HTTP layer: wiring and routes. Routes do HTTP only; the work is in app/pipeline.py.

Tests override get_repository here, in one place.
"""

import uuid
from functools import lru_cache
from typing import Annotated

import httpx
import jwt
from fastapi import APIRouter, Depends, Query, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import settings
from app.core import DependencyUnavailableError, ForbiddenError, InvalidRatingError, NotFoundError, UnauthenticatedError
from app.evidence import ModelTools, PeerWarningService
from app.pipeline import Orchestrator
from app.schemas import RCA, Alert, DemoResetRequest, ErrorResponse, Rating, RatingEnvelope, RatingRequest, RatingSummary
from app.security import FEEDBACK_PERMISSION, Actor, verify_access_token
from app.sources import FileRuleSource, fetch_confirmed_verdicts
from app.storage import RCARepository, build_repository, summarize
from app.summary import SummaryWriter

# ======================================================================
# Wiring
# ======================================================================
#
# Wiring. Routes say what they need; this decides where it comes from,
# and tests override it in one place.


@lru_cache(maxsize=1)
def get_repository() -> RCARepository:
    return build_repository()


@lru_cache(maxsize=1)
def get_rule_source() -> FileRuleSource:
    return FileRuleSource(settings.rules_path)


@lru_cache(maxsize=1)
def get_orchestrator() -> Orchestrator:
    return Orchestrator(
        model_tools=ModelTools(),
        peer_service=PeerWarningService(get_rule_source()),
        summary_writer=SummaryWriter(),
    )


_bearer = HTTPBearer(auto_error=False)


def rater(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]) -> Actor:
    """The signed-in user behind a rating write, verified from their token; 401 / 403 otherwise."""
    if credentials is None:
        raise UnauthenticatedError("A signed-in user's access token is required")
    try:
        actor = verify_access_token(credentials.credentials, settings.jwt_public_keys)
    except jwt.InvalidTokenError as exc:
        raise UnauthenticatedError("Invalid or expired access token") from exc
    if FEEDBACK_PERMISSION not in actor.permissions:
        raise ForbiddenError(f"Missing required permission: {FEEDBACK_PERMISSION}")
    return actor


RepositoryDep = Annotated[RCARepository, Depends(get_repository)]
OrchestratorDep = Annotated[Orchestrator, Depends(get_orchestrator)]
RaterDep = Annotated[Actor, Depends(rater)]


# ======================================================================
# Health routes
# ======================================================================

health_router = APIRouter(tags=["health"])


@health_router.get("/health", summary="Liveness: the process is up")
def health() -> dict:
    return {"status": "ok"}


@health_router.get("/health/ready", summary="Readiness: storage answers")
def ready(repository: RepositoryDep) -> dict:
    if not repository.healthy():
        raise DependencyUnavailableError("RCA storage is not reachable")
    return {"status": "ready"}


# ======================================================================
# RCA routes
# ======================================================================

rca_router = APIRouter(tags=["rca"], responses={422: {"model": ErrorResponse}})


@rca_router.post(
    "/investigate",
    response_model=RCA,
    status_code=status.HTTP_201_CREATED,
    summary="Investigate an alert and store the RCA",
)
def investigate(alert: Alert, orchestrator: OrchestratorDep, repository: RepositoryDep) -> RCA:
    # An alert already investigated returns the stored RCA, so a repeated
    # alert never costs a second LLM call.
    existing = repository.get_by_alert(alert.alert_id)
    if existing is not None:
        return existing
    return repository.add(orchestrator.investigate(alert))


@rca_router.get("/rca", response_model=list[RCA], summary="Recent RCAs, newest first")
def list_rcas(
    repository: RepositoryDep,
    limit: int = Query(50, ge=1),
    include_reset: bool = Query(False, description="Include RCAs hidden by a demo reset"),
) -> list[RCA]:
    return repository.list(min(limit, settings.max_page_size), include_reset)


@rca_router.get(
    "/rca/{rca_id}",
    response_model=RCA,
    responses={404: {"model": ErrorResponse}},
    summary="One RCA",
)
def get_rca(
    rca_id: uuid.UUID,
    repository: RepositoryDep,
    include_reset: bool = Query(False, description="Also return an RCA hidden by a demo reset"),
) -> RCA:
    result = repository.get(rca_id, include_reset)
    if result is None:
        raise NotFoundError(f"No RCA with id {rca_id}")
    return result


# ======================================================================
# Rating routes: was the RCA right? (HLD rca-feedback §4.2, §4.3)
# ======================================================================


def _visible(repository: RCARepository, rca_id: uuid.UUID) -> RCA:
    """The RCA, or 404. A demo reset hides its rating with it."""
    rca = repository.get(rca_id)
    if rca is None:
        raise NotFoundError(f"No RCA with id {rca_id}")
    return rca


@rca_router.put(
    "/rca/{rca_id}/rating",
    response_model=Rating,
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
    summary="Rate the RCA right or wrong (alerts:feedback)",
)
def rate_rca(rca_id: uuid.UUID, actor: RaterDep, body: RatingRequest, repository: RepositoryDep) -> Rating:
    rca = _visible(repository, rca_id)
    if body.correct_cause == rca.likely_cause:
        raise InvalidRatingError(f"The RCA already said {rca.likely_cause}; name a different cause or leave it out")
    return repository.rate(rca.id, body, actor)


@rca_router.get(
    "/rca/{rca_id}/rating",
    response_model=RatingEnvelope,
    responses={404: {"model": ErrorResponse}},
    summary="The RCA's current rating, or null",
)
def get_rating(rca_id: uuid.UUID, repository: RepositoryDep) -> RatingEnvelope:
    rca = _visible(repository, rca_id)
    return RatingEnvelope(rca_id=rca.id, rating=repository.get_rating(rca.id))


@rca_router.get("/ratings/summary", response_model=RatingSummary, summary="How often RCAs are rated right")
def ratings_summary(
    repository: RepositoryDep,
    include_reset: bool = Query(False, description="Also count RCAs hidden by a demo reset"),
) -> RatingSummary:
    return summarize(*repository.rated(include_reset))


# ======================================================================
# Demo routes
# ======================================================================

demo_router = APIRouter(tags=["demo"], responses={422: {"model": ErrorResponse}})


@demo_router.post(
    "/demo/reset",
    summary="Hide the RCAs of these alerts (never deletes them)",
)
def demo_reset(body: DemoResetRequest, repository: RepositoryDep) -> dict:
    return {"hidden": repository.reset(body.alert_ids)}


# ======================================================================
# Judge poller
# ======================================================================


def new_confirmed_alerts(client: httpx.Client, skip: set[str]) -> list[Alert]:
    """Confirmed verdicts with no stored RCA, minus the alert ids in `skip` (already queued)."""
    repository = get_repository()
    return [
        alert
        for alert in fetch_confirmed_verdicts(client)
        if alert.alert_id not in skip and repository.get_by_alert(alert.alert_id) is None
    ]


def investigate_and_store(alert: Alert) -> bool:
    """Investigate one alert and store the RCA. False if another writer stored one for this alert first."""
    rca = get_orchestrator().investigate(alert)
    # add() returns the stored RCA; if POST /investigate won the race, it's not ours.
    return get_repository().add(rca).id == rca.id


def poll_judge_once(client: httpx.Client) -> int:
    """One fetch, then investigate inline. Returns how many RCAs were stored. The service uses main._poll_judge."""
    return sum(investigate_and_store(alert) for alert in new_confirmed_alerts(client, set()))


# ======================================================================
# All routes
# ======================================================================

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(rca_router)
api_router.include_router(demo_router)
