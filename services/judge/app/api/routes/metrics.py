"""Daily alert metrics (SCRUM-196): counts and the labelled false-alarm rate."""

from datetime import date

from fastapi import APIRouter, Query

from app.api.deps import RepositoryDep
from app.core.errors import ValidationError
from app.domain.episodes import lead_time_summary
from app.domain.metrics import daily_alert_metrics
from app.schemas import AlertDayMetrics, AlertMetricsResponse, LeadTimeSummary

router = APIRouter(tags=["metrics"])


@router.get(
    "/metrics/alerts",
    response_model=AlertMetricsResponse,
    summary="Daily alert volume, labelled labels and false-alarm rate",
)
def alert_metrics(
    repository: RepositoryDep,
    host: str | None = None,
    from_: date = Query(alias="from"),
    to_: date = Query(alias="to"),
) -> AlertMetricsResponse:
    try:
        days = daily_alert_metrics(repository.alert_evidence(), host, from_, to_)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    return AlertMetricsResponse(
        host=host,
        from_date=from_,
        to_date=to_,
        days=[AlertDayMetrics(**vars(day)) for day in days],
    )


@router.get(
    "/metrics/lead-time",
    response_model=LeadTimeSummary,
    summary="How many breaches the forecast warned of, and how early (all episodes on record)",
)
def lead_time(repository: RepositoryDep) -> LeadTimeSummary:
    return lead_time_summary(repository.list_episodes())
