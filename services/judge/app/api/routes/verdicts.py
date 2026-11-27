import uuid
from datetime import datetime, timedelta

from fastapi import APIRouter, Query, status

from app.api.deps import AcknowledgerDep, RepositoryDep
from app.config import settings
from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.domain.feedback import normalize_note
from app.domain.judging import ThresholdJudge
from app.domain.policy import resolve_threshold
from app.schemas import AcknowledgeRequest, ErrorResponse, JudgeResult, SubmitRequest, VerdictState

router = APIRouter(tags=["verdicts"], responses={422: {"model": ErrorResponse}})


@router.post(
    "/submit",
    response_model=JudgeResult,
    status_code=status.HTTP_201_CREATED,
    summary="Judge a flagged host",
)
def submit(submission: SubmitRequest, repository: RepositoryDep) -> JudgeResult:
    # The newest policy, read per decision: an admin's change applies to the
    # next submit, never to verdicts already stored.
    policy = repository.current_policy()
    confirm_at = resolve_threshold(policy.policy.confirm_threshold, policy.policy.host_overrides, submission.host)
    result = ThresholdJudge(confirm_at=confirm_at).decide(submission)
    # Into the host's incident: a repeat of an open one only counts towards it.
    quiet = timedelta(minutes=settings.incident_quiet_minutes)
    return repository.record(result.model_copy(update={"policy_version": policy.version}), quiet=quiet)


def _cursor(after: str) -> tuple[datetime, uuid.UUID]:
    """`<created_at ISO-8601>,<id>`, as a previous page's last verdict gives it."""
    try:
        created_at, result_id = after.rsplit(",", 1)
        parsed = datetime.fromisoformat(created_at)
        if parsed.tzinfo is None:
            raise ValueError("no timezone")
        return parsed, uuid.UUID(result_id)
    except ValueError as exc:
        raise ValidationError("after: must be '<created_at with timezone>,<id>'") from exc


@router.get(
    "/verdicts",
    response_model=list[JudgeResult],
    summary="Recent verdicts, newest first; or with `after`, the ones since, oldest first",
)
def list_verdicts(
    repository: RepositoryDep,
    limit: int = Query(50, ge=1),
    state: VerdictState | None = None,
    after: str | None = None,
    simulated: bool | None = None,
    include_reset: bool = False,
) -> list[JudgeResult]:
    return repository.list(
        min(limit, settings.max_page_size), state, _cursor(after) if after else None, simulated, include_reset
    )


@router.get(
    "/verdicts/{result_id}",
    response_model=JudgeResult,
    responses={404: {"model": ErrorResponse}},
    summary="One verdict",
)
def get_verdict(result_id: uuid.UUID, repository: RepositoryDep, include_reset: bool = False) -> JudgeResult:
    result = repository.get(result_id, include_reset)
    if result is None:
        raise NotFoundError(f"No verdict with id {result_id}")
    return result


@router.post(
    "/verdicts/{result_id}/acknowledgement",
    response_model=JudgeResult,
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
    summary="Take ownership of a verdict; the first acknowledgement wins",
)
def acknowledge(
    result_id: uuid.UUID,
    actor: AcknowledgerDep,
    repository: RepositoryDep,
    request: AcknowledgeRequest | None = None,
) -> JudgeResult:
    result = repository.acknowledge(result_id, actor=actor, note=normalize_note(request.note if request else None))
    if result is None:
        raise NotFoundError(f"No verdict with id {result_id}")
    ack = result.acknowledgement
    # The same user again is a safe retry; anyone else lost the race.
    if ack.by != actor.id:
        raise ConflictError(
            f"Already acknowledged by {ack.by_name} at {ack.at:%Y-%m-%d %H:%M} UTC",
            current=result.model_dump(mode="json"),
        )
    return result


@router.delete(
    "/verdicts/{result_id}/acknowledgement",
    response_model=JudgeResult,
    responses={404: {"model": ErrorResponse}},
    summary="Reopen a verdict, e.g. after a mis-click or to hand it back",
)
def unacknowledge(result_id: uuid.UUID, actor: AcknowledgerDep, repository: RepositoryDep) -> JudgeResult:
    result = repository.unacknowledge(result_id, actor=actor)
    if result is None:
        raise NotFoundError(f"No verdict with id {result_id}")
    return result
