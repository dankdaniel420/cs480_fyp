"""
Wiring. Routes declare what they need; this module decides where it comes
from, and tests override it in one place.
"""

from functools import lru_cache
from typing import Annotated

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import settings
from app.core.errors import ForbiddenError, UnauthenticatedError
from app.core.security import (
    ACKNOWLEDGE_PERMISSION,
    FEEDBACK_PERMISSION,
    THRESHOLDS_PERMISSION,
    Actor,
    verify_access_token,
)
from app.repositories import JudgeResultRepository, build_repository
from app.repositories.latest_forecasts import LatestForecasts

# auto_error off: a missing token is our 401 in the shared error shape.
_bearer = HTTPBearer(auto_error=False)


@lru_cache(maxsize=1)
def get_repository() -> JudgeResultRepository:
    return build_repository()


@lru_cache(maxsize=1)
def get_forecasts() -> LatestForecasts:
    return LatestForecasts()


def get_current_actor(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]) -> Actor:
    """Who is acting, from the user's gateway-signed access token, verified here
    again: the judge trusts no caller just for reaching it."""
    if credentials is None:
        raise UnauthenticatedError("A signed-in user's access token is required")
    try:
        return verify_access_token(credentials.credentials, settings.jwt_public_keys)
    except jwt.InvalidTokenError as exc:
        raise UnauthenticatedError("Invalid or expired access token") from exc


CurrentActorDep = Annotated[Actor, Depends(get_current_actor)]


def require_permission(permission: str):
    """A dependency that admits only a verified actor holding `permission`."""

    def _dependency(actor: CurrentActorDep) -> Actor:
        if not actor.can(permission):
            raise ForbiddenError(f"Missing required permission: {permission}")
        return actor

    return _dependency


RepositoryDep = Annotated[JudgeResultRepository, Depends(get_repository)]
ForecastsDep = Annotated[LatestForecasts, Depends(get_forecasts)]
FeedbackAuthorDep = Annotated[Actor, Depends(require_permission(FEEDBACK_PERMISSION))]
AcknowledgerDep = Annotated[Actor, Depends(require_permission(ACKNOWLEDGE_PERMISSION))]
ThresholdWriterDep = Annotated[Actor, Depends(require_permission(THRESHOLDS_PERMISSION))]
