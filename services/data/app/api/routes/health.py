from fastapi import APIRouter

from app.api.deps import SourceDep
from app.config import settings
from app.core.errors import DependencyError

router = APIRouter(tags=["health"])


@router.get("/health", summary="Liveness: the process is up")
def health() -> dict:
    return {"status": "ok", "service": settings.service_name}


@router.get("/health/ready", summary="Readiness: the ingestion source is reachable")
def ready(source: SourceDep) -> dict:
    if not source.healthy():
        raise DependencyError("Ingestion source is unreachable")
    return {"status": "ready", "service": settings.service_name}
