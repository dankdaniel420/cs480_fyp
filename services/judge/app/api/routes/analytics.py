"""
Management analytics: read-only aggregates over incidents, in alert time.
Prediction analytics are in data time, over the breach episodes.
"""

from datetime import date, timedelta

from fastapi import APIRouter, Query

from app.api.deps import RepositoryDep
from app.config import settings
from app.core.errors import ValidationError
from app.domain.analytics import (
    FLAG_WINDOW,
    PREDICTION_WINDOW,
    check_range,
    day_start,
    incident_rows,
    prediction_report,
    response_report,
    widest_window,
)
from app.domain.labels import followed_ids, score_histogram
from app.schemas import ErrorResponse, IncidentRow, PredictionReport, ResponseReport
from app.schemas.judge import SourceService
from app.schemas.labels import ScoreHistogram

router = APIRouter(tags=["analytics"], responses={422: {"model": ErrorResponse}})


def _quiet() -> timedelta:
    return timedelta(minutes=settings.incident_quiet_minutes)


@router.get(
    "/analytics/response",
    response_model=ResponseReport,
    summary="Confirmed alerts, labels and response times for a period, against the one before",
)
def response(
    repository: RepositoryDep,
    from_: date = Query(alias="from"),
    to_: date = Query(alias="to"),
    weeks: int = 8,
    site: str | None = None,
    host: str | None = None,
) -> ResponseReport:
    try:
        check_range(from_, to_, weeks)
        # Close the quiet ones first, so "open with no owner" is true at this read.
        repository.close_quiet_incidents(_quiet())
        facts = repository.incident_facts(*widest_window(from_, to_, weeks))
        return response_report(facts, from_, to_, weeks, site, host, followed_ids(facts, repository.list_episodes()))
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc


@router.get(
    "/analytics/incidents",
    response_model=list[IncidentRow],
    summary="The period's confirmed incidents, newest first: the rows behind the totals",
)
def incidents(
    repository: RepositoryDep,
    from_: date = Query(alias="from"),
    to_: date = Query(alias="to"),
    site: str | None = None,
    host: str | None = None,
    limit: int = Query(50, ge=1),
) -> list[IncidentRow]:
    try:
        check_range(from_, to_, 1)
        repository.close_quiet_incidents(_quiet())
        facts = repository.incident_facts(day_start(from_), day_start(to_))
        return incident_rows(facts, from_, to_, site, host, min(limit, settings.max_page_size))
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc


@router.get(
    "/analytics/prediction",
    response_model=PredictionReport,
    summary="Breaches warned of, lead times and false warnings for a period, against the one before (data time)",
)
def prediction(
    repository: RepositoryDep,
    from_: date = Query(alias="from"),
    to_: date = Query(alias="to"),
    weeks: int = 8,
    site: str | None = None,
    host: str | None = None,
    metric: str | None = None,
) -> PredictionReport:
    try:
        check_range(from_, to_, weeks)
        # One read of the widest window; episodes are placed by their breach or warning, in data time.
        start, end = widest_window(from_, to_, weeks)
        episodes = repository.list_episodes(start=start, end=end)
        alerted = repository.alert_host_days(day_start(from_), day_start(to_), site, host)
        # Back far enough for prediction's flags before the earliest breach, as well as an hour either side of each.
        flags = repository.flags_near(start - max(FLAG_WINDOW, PREDICTION_WINDOW), end + FLAG_WINDOW)
        return prediction_report(episodes, from_, to_, weeks, site, host, metric, alerted, flags)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc


@router.get(
    "/analytics/scores",
    response_model=ScoreHistogram,
    summary="The period's incidents by peak score and truth class: what a candidate confirm line would cut",
)
def scores(
    repository: RepositoryDep,
    from_: date = Query(alias="from"),
    to_: date = Query(alias="to"),
    source: SourceService | None = None,
    host: str | None = None,
) -> ScoreHistogram:
    try:
        check_range(from_, to_, 1)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    repository.close_quiet_incidents(_quiet())
    return score_histogram(
        repository.incident_facts(day_start(from_), day_start(to_)),
        repository.list_episodes(),
        repository.current_policy(),
        from_date=from_,
        to_date=to_,
        source=source,
        host=host,
    )
