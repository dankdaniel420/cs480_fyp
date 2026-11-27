"""
Demo reset: hide everything the incident injector caused, keep the rows.

Unauthenticated like /submit: the gateway is the only public entry and calls this.
Real rows are never touched; hidden ones stay for statistics and `?include_reset=true`.
"""

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import RepositoryDep

router = APIRouter(tags=["demo"])


class ResetResponse(BaseModel):
    hidden_verdicts: int
    hidden_incidents: int
    # The verdicts hidden by this call, so the gateway can hide their notifications and RCA results.
    verdict_ids: list[str]


@router.post("/demo/reset", response_model=ResetResponse, summary="Hide every simulated verdict and incident")
def reset_demo(repository: RepositoryDep) -> ResetResponse:
    ids, incidents = repository.reset_simulated()
    return ResetResponse(hidden_verdicts=len(ids), hidden_incidents=incidents, verdict_ids=[str(i) for i in ids])
