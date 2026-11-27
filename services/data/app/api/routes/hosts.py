from datetime import datetime, timedelta

from fastapi import APIRouter, Query

from app.api.deps import SourceDep
from app.core.errors import NotFoundError, ValidationError
from app.domain.grid import site_of
from app.schemas import METRIC_KEYS, ErrorResponse, Host, HostMetrics

# What a request without `since` returns, however long readings are kept.
DEFAULT_RANGE_HOURS = 24

router = APIRouter(tags=["hosts"], responses={422: {"model": ErrorResponse}})


@router.get("/hosts", response_model=list[Host], summary="Every host reporting metrics")
def list_hosts(source: SourceDep) -> list[Host]:
    last_seen = source.latest_bucket()
    return [Host(host=host, site=site_of(host), last_seen=last_seen) for host in source.hosts()]


@router.get(
    "/hosts/{host}/metrics",
    response_model=HostMetrics,
    responses={404: {"model": ErrorResponse}},
    summary="One host's metric series over a time range",
)
def host_metrics(
    host: str,
    source: SourceDep,
    since: datetime | None = Query(None, description="ISO-8601 with a timezone"),
    until: datetime | None = Query(None, description="ISO-8601 with a timezone"),
    metrics: str | None = Query(None, description="Comma-separated metric keys; default all"),
) -> HostMetrics:
    if host not in source.hosts():
        raise NotFoundError(f"No host named {host}")

    keys = _requested_keys(metrics)
    since, until = _requested_range(since, until, source.latest_bucket())
    return HostMetrics(
        host=host,
        site=site_of(host),
        metrics=keys,
        points=source.series(host, since, until, keys),
        retained_since=source.oldest_bucket(host),
    )


def _requested_keys(metrics: str | None) -> list[str]:
    if not metrics:
        return list(METRIC_KEYS)
    keys = [key.strip() for key in metrics.split(",") if key.strip()]
    unknown = [key for key in keys if key not in METRIC_KEYS]
    if unknown:
        raise ValidationError(f"Unknown metrics: {', '.join(unknown)}")
    return keys


def _requested_range(since: datetime | None, until: datetime | None, newest: datetime) -> tuple[datetime, datetime]:
    # Default to the feed's newest bucket, not the wall clock: replayed exports are in the past.
    until = until or newest
    since = since or until - timedelta(hours=DEFAULT_RANGE_HOURS)
    if since.tzinfo is None or until.tzinfo is None:
        raise ValidationError("since and until must include a timezone")
    if since > until:
        raise ValidationError("since must be before until")
    return since, until
