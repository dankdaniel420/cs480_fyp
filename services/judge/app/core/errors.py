"""
One error shape for every failure the service can return:

    {"error": {"code": "not_found", "message": "...", "request_id": "..."}}

Clients (and the gateway proxying them) should never have to tell a validation
error from an unhandled crash by guessing at the body.
"""

import logging

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.context import get_request_id

logger = logging.getLogger(__name__)


class ApiError(Exception):
    """A failure the service recognises and can describe to the caller."""

    def __init__(self, status_code: int, code: str, message: str, current: dict | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        # What the caller conflicted with, so it can show it and let them retry.
        self.current = current


class NotFoundError(ApiError):
    def __init__(self, message: str) -> None:
        super().__init__(status.HTTP_404_NOT_FOUND, "not_found", message)


class ValidationError(ApiError):
    def __init__(self, message: str) -> None:
        super().__init__(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_request", message)


class DependencyError(ApiError):
    def __init__(self, message: str) -> None:
        super().__init__(status.HTTP_503_SERVICE_UNAVAILABLE, "dependency_unavailable", message)


class ConflictError(ApiError):
    """Someone got there first: carries the current state as `current`."""

    def __init__(self, message: str, current: dict) -> None:
        super().__init__(status.HTTP_409_CONFLICT, "conflict", message, current)


class UnauthenticatedError(ApiError):
    """No verified identity on the request. Distinct from "no permission"."""

    def __init__(self, message: str) -> None:
        super().__init__(status.HTTP_401_UNAUTHORIZED, "unauthenticated", message)


class ForbiddenError(ApiError):
    """A verified actor who lacks the permission the route requires."""

    def __init__(self, message: str) -> None:
        super().__init__(status.HTTP_403_FORBIDDEN, "forbidden", message)


def error_body(code: str, message: str, current: dict | None = None) -> dict:
    error = {"code": code, "message": message, "request_id": get_request_id()}
    if current is not None:
        error["current"] = current
    return {"error": error}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content=error_body(exc.code, exc.message, exc.current))

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content=error_body("http_error", str(exc.detail)))

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        first = exc.errors()[0]
        field = ".".join(str(part) for part in first["loc"][1:]) or "request"
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content=error_body("invalid_request", f"{field}: {first['msg']}"),
        )

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception) -> JSONResponse:
        # Logged with the stack trace; the caller gets nothing internal back.
        logger.exception("Unhandled error: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=error_body("internal_error", "Internal server error"),
        )
