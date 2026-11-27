from fastapi import APIRouter

from app.api.deps import RepositoryDep
from app.config import settings
from app.core.errors import DependencyError

router = APIRouter(tags=["health"])


@router.get("/health", summary="Liveness: the process is up")
def health() -> dict:
    return {"status": "ok", "service": settings.service_name}


@router.get("/health/ready", summary="Readiness: dependencies are reachable")
def ready(repository: RepositoryDep) -> dict:
    if not repository.healthy():
        raise DependencyError("Verdict storage is unreachable")
    return {"status": "ready", "service": settings.service_name, "policy_version": repository.current_policy().version}
