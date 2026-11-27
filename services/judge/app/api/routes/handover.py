"""
Shift handover: what happened since the last handover (computed on read), and the notes people leave.
A handover changes no incident; it stores the note with the summary as its author saw it.
"""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Query

from app.api.deps import AcknowledgerDep, RepositoryDep
from app.config import settings
from app.core.errors import ValidationError
from app.domain.handover import build_summary, check_since, default_since
from app.schemas import ErrorResponse, Handover, HandoverRequest, HandoverSummary

router = APIRouter(tags=["handover"], responses={422: {"model": ErrorResponse}})

# ponytail: every open real incident, with a ceiling no fleet reaches; paginate if one ever does.
_OPEN_LIMIT = 10_000


def _summary(repository: RepositoryDep, since: datetime | None) -> HandoverSummary:
    now = datetime.now(timezone.utc)
    if since is None:
        latest = repository.list_handovers(1)
        since = default_since(latest[0].created_at if latest else None, now)
    else:
        since = since if since.tzinfo else since.replace(tzinfo=timezone.utc)
        try:
            check_since(since, now)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
    # Close the quiet ones first, so "open" is true at this read, as in /analytics/response.
    repository.close_quiet_incidents(timedelta(minutes=settings.incident_quiet_minutes))
    open_incidents = repository.list_incidents(_OPEN_LIMIT, status="open", simulated=False)
    return build_summary(
        since,
        now,
        repository.incident_facts(since, now),
        open_incidents,
        repository.last_comments([i.id for i in open_incidents]),
        repository.resolved_incidents(since, now),
        repository.active_snoozes(),
    )


@router.get(
    "/handover/summary",
    response_model=HandoverSummary,
    summary="What happened since the last handover (or 12 hours ago): counts, what is open, what was resolved, who is snoozed",
)
def handover_summary(repository: RepositoryDep, since: datetime | None = None) -> HandoverSummary:
    return _summary(repository, since)


@router.get("/handovers", response_model=list[Handover], summary="Past handovers, newest first")
def list_handovers(repository: RepositoryDep, limit: int = Query(6, ge=1, le=50)) -> list[Handover]:
    return repository.list_handovers(limit)


@router.post(
    "/handovers",
    response_model=Handover,
    status_code=201,
    summary="Hand over the shift: store the note with the summary as it is now",
)
def create_handover(request: HandoverRequest, actor: AcknowledgerDep, repository: RepositoryDep) -> Handover:
    return repository.add_handover(actor=actor, note=request.note, summary=_summary(repository, None))
