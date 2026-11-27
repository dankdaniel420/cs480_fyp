"""
Labels: what still needs one, how many there are, and the export monitoring checks a model against.
All read-only; a label is written by `POST /verdicts/{id}/feedback`, by a person.
"""

from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Query
from pydantic import AwareDatetime

from app.api.deps import RepositoryDep
from app.config import settings
from app.core.errors import ValidationError
from app.domain.analytics import check_range, day_start
from app.domain.labels import QUEUE_DAYS, export_rows, queue_rows, summary, waiting
from app.domain.suggestions import SuggestionParams
from app.repositories import JudgeResultRepository
from app.schemas import ErrorResponse
from app.schemas.labels import LabelExportRow, LabelQueue, LabelSummary

router = APIRouter(tags=["labels"], responses={422: {"model": ErrorResponse}})


def _waiting_facts(repository: JudgeResultRepository):
    """The last QUEUE_DAYS of incidents, with the quiet ones closed first so "resolved" is true at this read."""
    repository.close_quiet_incidents(timedelta(minutes=settings.incident_quiet_minutes))
    now = datetime.now(timezone.utc)
    return repository.incident_facts(now - timedelta(days=QUEUE_DAYS), now)


@router.get(
    "/labels/queue", response_model=LabelQueue, summary="Resolved, confirmed incidents that still need a label, newest first"
)
def label_queue(repository: RepositoryDep, limit: int = Query(50, ge=1)) -> LabelQueue:
    count, rows = queue_rows(_waiting_facts(repository), repository.list_episodes(), min(limit, settings.max_page_size))
    return LabelQueue(waiting=count, rows=rows)


@router.get(
    "/labels/summary", response_model=LabelSummary, summary="How many incidents are labelled, and how many labels a host has"
)
def label_summary(repository: RepositoryDep, since: AwareDatetime | None = None, host: str | None = None) -> LabelSummary:
    return summary(
        repository.feedback_evidence(),
        len(waiting(_waiting_facts(repository))),
        since=since,
        host=host,
        needed=SuggestionParams().min_labels,
    )


@router.get(
    "/labels",
    response_model=list[LabelExportRow],
    summary="Labelled incidents placed in the range, oldest first: what monitoring checks a model against",
)
def labels(repository: RepositoryDep, from_: date = Query(alias="from"), to_: date = Query(alias="to")) -> list[LabelExportRow]:
    try:
        check_range(from_, to_, 1)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    return export_rows(repository.incident_facts(day_start(from_), day_start(to_)))
