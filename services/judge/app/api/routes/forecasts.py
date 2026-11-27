import logging
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Query, status

from app.api.deps import ForecastsDep, RepositoryDep
from app.config import settings
from app.domain.episodes import observations
from app.domain.outlook import build_outlook
from app.schemas import ErrorResponse, ForecastBatch, ForecastRecord, ForecastsAccepted, Outlook

logger = logging.getLogger(__name__)

router = APIRouter(tags=["forecasts"], responses={422: {"model": ErrorResponse}})


@router.post(
    "/forecasts",
    response_model=ForecastsAccepted,
    status_code=status.HTTP_201_CREATED,
    summary="Take one batch's forecasts; each host's replaces its previous one",
)
def take_forecasts(batch: ForecastBatch, forecasts: ForecastsDep, repository: RepositoryDep) -> ForecastsAccepted:
    received = datetime.now(timezone.utc)
    records = [
        ForecastRecord(
            id=uuid.uuid4(),
            source_id=batch.source_id,
            origin=batch.origin,
            horizon_h=batch.horizon_h,
            flag_score=batch.flag_score,
            history_h=batch.history_h,
            created_at=received,
            **host.model_dump(),
        )
        for host in batch.hosts
    ]
    forecasts.replace(records)
    # Stored first, tracked second: a tracking error must not lose the forecast. The next batch tracks from
    # what is on record, and a breach lasts several batches, so one missed batch moves no lead time.
    try:
        repository.track_episodes(
            [obs for record in records for obs in observations(record)],
            source_id=batch.source_id,
            horizon_h=batch.horizon_h,
            flag_score=batch.flag_score,
        )
    except Exception:
        logger.exception("Could not track breach episodes for %s", batch.source_id)
    return ForecastsAccepted(accepted=len(records))


@router.get("/forecasts", response_model=list[ForecastRecord], summary="Each host's newest forecast, newest first")
def list_forecasts(forecasts: ForecastsDep, host: str | None = None, limit: int = Query(50, ge=1)) -> list[ForecastRecord]:
    return forecasts.list(host, min(limit, settings.max_page_size))


@router.get("/outlook", response_model=Outlook, summary="What the held forecasts say is likely to breach, soonest first")
def risk_outlook(forecasts: ForecastsDep, repository: RepositoryDep, limit: int = Query(50, ge=1)) -> Outlook:
    # Closed first, as every incident read does, so a quiet incident is not linked as open.
    repository.close_quiet_incidents(timedelta(minutes=settings.incident_quiet_minutes))
    incidents = repository.list_incidents(settings.max_page_size, status="open", simulated=False)
    records = forecasts.list(None, settings.max_page_size)
    # ponytail: every episode, a few a day; read only the pending and recent ones if the table ever grows large.
    episodes = repository.list_episodes()
    return build_outlook(
        records, {incident.host: incident.id for incident in incidents}, min(limit, settings.max_page_size), episodes
    )
