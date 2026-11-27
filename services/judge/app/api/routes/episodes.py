"""Breach episodes: did the forecast warn of a breach, and how early. Read-only; the forecasts write them."""

import uuid
from datetime import date

from fastapi import APIRouter, Query

from app.api.deps import RepositoryDep
from app.config import settings
from app.core.errors import NotFoundError, ValidationError
from app.domain.analytics import day_start
from app.domain.episodes import about_incident
from app.repositories.base import JudgeResultRepository
from app.schemas import Episode, EpisodeDetail, EpisodeOut, ErrorResponse, Outcome

router = APIRouter(tags=["episodes"], responses={404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}})


def _served(repository: JudgeResultRepository, episodes: list[Episode], kind: type[EpisodeOut] = EpisodeOut) -> list:
    """The episodes with the forecast alert each one's warning raised, when it raised one."""
    alerts = repository.forecast_verdicts([(e.host, e.source_id) for e in episodes if e.source_id])
    out = []
    for e in episodes:
        verdict_id, raised_in = alerts.get((e.host, e.source_id or ""), (None, None))
        out.append(kind(**e.model_dump(), forecast_verdict_id=verdict_id, forecast_incident_id=raised_in))
    return out


@router.get(
    "/episodes",
    response_model=list[EpisodeOut],
    response_model_exclude={"__all__": {"warning_forecast"}},
    summary="Breach episodes, newest first",
)
def list_episodes(
    repository: RepositoryDep,
    host: str | None = None,
    metric: str | None = None,
    incident_id: uuid.UUID | None = None,
    outcome: Outcome | None = None,
    from_: date | None = Query(None, alias="from"),
    to_: date | None = Query(None, alias="to"),
    site: str | None = None,
    limit: int = Query(50, ge=1),
) -> list[EpisodeOut]:
    """With `incident_id`: those of the incident's host whose span meets the span of its flags, in data time.
    With `from`/`to` (UTC days, `to` exclusive): those whose breach, or warning when none followed, is in that range."""
    limit = min(limit, settings.max_page_size)
    if from_ is not None and to_ is not None and from_ >= to_:
        raise ValidationError("from must be before to")
    start, end = (day_start(day) if day else None for day in (from_, to_))
    if incident_id is None:
        episodes = repository.list_episodes(host, metric, outcome, limit, start, end, site)
    else:
        incident = repository.get_incident(incident_id)
        if incident is None:
            raise NotFoundError(f"No incident with id {incident_id}")
        episodes = [e for e in repository.list_episodes(incident.host, metric, outcome) if about_incident(e, incident)][:limit]
    return _served(repository, episodes)


@router.get(
    "/episodes/{episode_id}", response_model=EpisodeDetail, summary="One episode, with the forecast its warning was raised on"
)
def get_episode(episode_id: uuid.UUID, repository: RepositoryDep) -> EpisodeDetail:
    episode = repository.get_episode(episode_id)
    if episode is None:
        raise NotFoundError(f"No episode with id {episode_id}")
    return _served(repository, [episode], EpisodeDetail)[0]
