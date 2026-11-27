"""
Incidents: one host's run of flags, read as one thing. The quiet ones are
closed on every read, so a list never shows an incident as open after its
quiet period has passed.
"""

import uuid
from datetime import timedelta

from fastapi import APIRouter, Query

from app.api.deps import AcknowledgerDep, RepositoryDep
from app.config import settings
from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.domain.activity import entry_of, timeline
from app.domain.feedback import normalize_note
from app.domain.labels import breach_evidence
from app.repositories.base import OpenIncidentExists
from app.schemas import (
    ActivityEntry,
    AssignRequest,
    CommentRequest,
    ErrorResponse,
    Incident,
    IncidentDetail,
    IncidentStatus,
    ReopenRequest,
    ResolveRequest,
    SnoozeRequest,
)

router = APIRouter(tags=["incidents"], responses={404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}})


def _quiet() -> timedelta:
    return timedelta(minutes=settings.incident_quiet_minutes)


@router.get("/incidents", response_model=list[Incident], summary="Incidents, most recently flagged first")
def list_incidents(
    repository: RepositoryDep,
    limit: int = Query(50, ge=1),
    status: IncidentStatus | None = None,
    simulated: bool | None = None,
    include_reset: bool = False,
) -> list[Incident]:
    repository.close_quiet_incidents(_quiet())
    return repository.list_incidents(min(limit, settings.max_page_size), status, simulated, include_reset)


@router.get("/incidents/{incident_id}", response_model=IncidentDetail, summary="One incident and its verdicts, oldest first")
def get_incident(incident_id: uuid.UUID, repository: RepositoryDep, include_reset: bool = False) -> IncidentDetail:
    repository.close_quiet_incidents(_quiet())
    incident = repository.get_incident(incident_id, include_reset)
    if incident is None:
        raise NotFoundError(f"No incident with id {incident_id}")
    evidence = (
        None
        if incident.simulated
        else breach_evidence(incident.first_observed_at, incident.last_observed_at, repository.list_episodes(incident.host))
    )
    return IncidentDetail(incident=incident, verdicts=repository.incident_verdicts(incident_id), evidence=evidence)


@router.get(
    "/incidents/{incident_id}/activity",
    response_model=list[ActivityEntry],
    summary="Everything that happened to an incident, oldest first: people's actions plus the judge's own facts",
)
def get_activity(incident_id: uuid.UUID, repository: RepositoryDep) -> list[ActivityEntry]:
    repository.close_quiet_incidents(_quiet())
    incident = repository.get_incident(incident_id)
    if incident is None:
        raise NotFoundError(f"No incident with id {incident_id}")
    verdicts = repository.incident_verdicts(incident_id)
    # The label lives on the incident's first verdict (api/routes/feedback.py: _label_holder).
    labels = repository.feedback_history(verdicts[0].id) if verdicts else []
    return timeline(incident, verdicts, labels, repository.incident_events(incident_id))


@router.post(
    "/incidents/{incident_id}/comments",
    response_model=ActivityEntry,
    status_code=201,
    summary="Leave a comment on an incident, open or resolved; it cannot be edited or deleted",
)
def add_comment(
    incident_id: uuid.UUID, request: CommentRequest, actor: AcknowledgerDep, repository: RepositoryDep
) -> ActivityEntry:
    event = repository.add_comment(incident_id, actor=actor, text=request.text)
    if event is None:
        raise NotFoundError(f"No incident with id {incident_id}")
    return entry_of(event)


@router.post(
    "/incidents/{incident_id}/resolution",
    response_model=Incident,
    summary="Resolve an incident by hand; the next flag for its host opens a new one",
)
def resolve_incident(
    incident_id: uuid.UUID, actor: AcknowledgerDep, repository: RepositoryDep, request: ResolveRequest | None = None
) -> Incident:
    incident = repository.resolve_incident(incident_id, actor=actor, note=normalize_note(request.note if request else None))
    if incident is None:
        raise NotFoundError(f"No incident with id {incident_id}")
    return incident


@router.put(
    "/incidents/{incident_id}/assignment",
    response_model=Incident,
    responses={409: {"model": ErrorResponse}},
    summary="Hand an open incident to a named colleague (or take it over), replacing its acknowledgement",
)
def assign_incident(
    incident_id: uuid.UUID, request: AssignRequest, actor: AcknowledgerDep, repository: RepositoryDep
) -> Incident:
    note = normalize_note(request.note)
    if note is None and request.assignee_id != actor.id:
        raise ValidationError("note: a reason is required when assigning to someone else")
    repository.close_quiet_incidents(_quiet())
    incident = repository.assign_incident(
        incident_id, actor=actor, assignee_id=request.assignee_id, assignee_name=request.assignee_name, note=note
    )
    if incident is None:
        raise NotFoundError(f"No incident with id {incident_id}")
    if incident.status == "resolved":
        raise ConflictError("A resolved incident cannot be reassigned", incident.model_dump(mode="json"))
    return incident


@router.post(
    "/incidents/{incident_id}/reopening",
    response_model=Incident,
    responses={409: {"model": ErrorResponse}},
    summary="Take a resolved incident back to open, with its owner, label and history; a reason is required",
)
def reopen_incident(
    incident_id: uuid.UUID, request: ReopenRequest, actor: AcknowledgerDep, repository: RepositoryDep
) -> Incident:
    reason = normalize_note(request.reason)
    if reason is None:
        raise ValidationError("reason: must not be blank")
    repository.close_quiet_incidents(_quiet())  # a stale "open" one is really closed, so it must not block this
    try:
        incident = repository.reopen_incident(incident_id, actor=actor, reason=reason)
    except OpenIncidentExists as exists:
        raise ConflictError(
            f"{exists.current.host} already has a newer open incident", current=exists.current.model_dump(mode="json")
        ) from None
    if incident is None:
        raise NotFoundError(f"No incident with id {incident_id}")
    return incident


@router.put(
    "/incidents/{incident_id}/snooze",
    response_model=Incident,
    responses={409: {"model": ErrorResponse}},
    summary="Snooze the incident's host for 1, 4 or 24 hours: its inconclusive alerts and escalations notify nobody",
)
def snooze_incident(
    incident_id: uuid.UUID, request: SnoozeRequest, actor: AcknowledgerDep, repository: RepositoryDep
) -> Incident:
    reason = normalize_note(request.reason)
    if reason is None:
        raise ValidationError("reason: must not be blank")
    repository.close_quiet_incidents(_quiet())
    incident = repository.get_incident(incident_id)
    if incident is None:
        raise NotFoundError(f"No incident with id {incident_id}")
    if incident.status == "resolved":
        raise ConflictError("A resolved incident cannot be snoozed", current=incident.model_dump(mode="json"))
    snoozed = repository.snooze_host(incident_id, hours=request.hours, reason=reason, actor=actor)
    if snoozed is None:
        raise NotFoundError(f"No incident with id {incident_id}")
    return snoozed


@router.delete(
    "/incidents/{incident_id}/snooze",
    response_model=Incident,
    summary="End the incident's host's snooze at once; the incident comes back also when nothing was snoozed",
)
def end_snooze(incident_id: uuid.UUID, actor: AcknowledgerDep, repository: RepositoryDep) -> Incident:
    incident = repository.unsnooze_host(incident_id, actor=actor)
    if incident is None:
        raise NotFoundError(f"No incident with id {incident_id}")
    return incident
