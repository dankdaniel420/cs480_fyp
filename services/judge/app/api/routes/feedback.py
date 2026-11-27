"""
Operator feedback on verdicts.

One current label per incident, with every change retained in an immutable
history. It is stored on the incident's first verdict, which no later flag
displaces, so whichever of its verdicts a page asks about, the answer is the
same one label. Writes require the `alerts:feedback` permission and derive the
actor from verified claims; reads are open at the judge, as every other read
is — the gateway is what puts a signed-in user in front of them.
"""

import uuid

from fastapi import APIRouter, status

from app.api.deps import FeedbackAuthorDep, RepositoryDep
from app.core.errors import NotFoundError, ValidationError
from app.domain.feedback import normalize_note
from app.domain.labels import breach_evidence
from app.repositories import JudgeResultRepository
from app.schemas import (
    ErrorResponse,
    FeedbackHistoryEntry,
    FeedbackRecord,
    FeedbackRequest,
    VerdictFeedback,
)

router = APIRouter(tags=["feedback"], responses={404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}})


def _label_holder(repository: JudgeResultRepository, result_id: uuid.UUID) -> uuid.UUID:
    """The verdict an incident's label lives on: its first. 404 only when the
    verdict itself is missing; an unlabelled one is fine."""
    verdict = repository.get(result_id)
    if verdict is None:
        raise NotFoundError(f"No verdict with id {result_id}")
    if verdict.incident_id is None:
        return verdict.id
    return repository.incident_verdicts(verdict.incident_id)[0].id


def _breach_followed(repository: JudgeResultRepository, holder: uuid.UUID) -> bool:
    """Whether the judge itself finds breach evidence for the incident now: `suggested` is never taken on the client's word."""
    verdict = repository.get(holder)
    incident = repository.get_incident(verdict.incident_id) if verdict and verdict.incident_id else None
    if incident is None or incident.simulated:
        return False
    episodes = repository.list_episodes(incident.host)
    return breach_evidence(incident.first_observed_at, incident.last_observed_at, episodes) is not None


@router.post(
    "/verdicts/{result_id}/feedback",
    response_model=FeedbackRecord,
    status_code=status.HTTP_200_OK,
    summary="Write or replace the feedback label of a verdict's incident",
)
def set_feedback(
    result_id: uuid.UUID,
    request: FeedbackRequest,
    actor: FeedbackAuthorDep,
    repository: RepositoryDep,
) -> FeedbackRecord:
    holder = _label_holder(repository, result_id)
    if request.basis == "suggested" and not (request.label == "real_incident" and _breach_followed(repository, holder)):
        raise ValidationError("A suggested label is only a real incident that a breach followed")
    return repository.upsert_feedback(
        holder, label=request.label, note=normalize_note(request.note), actor=actor, basis=request.basis
    )


@router.get(
    "/verdicts/{result_id}/feedback",
    response_model=VerdictFeedback,
    summary="The current feedback label of a verdict's incident",
)
def get_feedback(result_id: uuid.UUID, repository: RepositoryDep) -> VerdictFeedback:
    return VerdictFeedback(verdict_id=result_id, feedback=repository.get_feedback(_label_holder(repository, result_id)))


@router.get(
    "/verdicts/{result_id}/feedback/history",
    response_model=list[FeedbackHistoryEntry],
    summary="Every feedback revision for a verdict's incident, oldest first",
)
def get_feedback_history(result_id: uuid.UUID, repository: RepositoryDep) -> list[FeedbackHistoryEntry]:
    return repository.feedback_history(_label_holder(repository, result_id))
