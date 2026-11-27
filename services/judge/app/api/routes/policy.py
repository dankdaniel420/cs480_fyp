"""
The judge's policy: readable by anyone the gateway lets through, changeable
only by a verified actor with `thresholds:write`. Every change is a new version
with who, when and why; a restore is saving an old version's values again.
Suggestions (SCRUM-194) are computed from feedback and never change it.
"""

import hashlib
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Query

from app.api.deps import RepositoryDep, ThresholdWriterDep
from app.config import settings
from app.core.errors import ConflictError, NotFoundError
from app.domain.labels import impact, impact_window
from app.domain.suggestions import suggestions_for_hosts
from app.repositories.base import PolicyConflict
from app.schemas import ErrorResponse, HostSuggestionOut, Policy, PolicyDocument, PolicySuggestions, PolicyUpdate
from app.schemas.labels import PolicyImpact

router = APIRouter(tags=["policy"], responses={422: {"model": ErrorResponse}})


@router.get("/policy", response_model=Policy, summary="The policy verdicts are judged by now")
def current_policy(repository: RepositoryDep) -> Policy:
    return repository.current_policy()


@router.get("/policy/history", response_model=list[Policy], summary="Every policy version, newest first")
def policy_history(repository: RepositoryDep, limit: int = Query(50, ge=1), offset: int = Query(0, ge=0)) -> list[Policy]:
    return repository.policy_history(min(limit, settings.max_page_size), offset)


@router.get(
    "/policy/{version}/impact",
    response_model=PolicyImpact,
    responses={404: {"model": ErrorResponse}},
    summary="What a policy version did: the same alerts at both lines, and what followed the change",
)
def policy_impact(version: int, repository: RepositoryDep) -> PolicyImpact:
    found = repository.get_policy(version)
    if found is None:
        raise NotFoundError(f"No policy version {version}")
    previous = repository.get_policy(version - 1)
    now = datetime.now(timezone.utc)
    repository.close_quiet_incidents(timedelta(minutes=settings.incident_quiet_minutes))
    window = impact_window(found, previous, now)
    facts = repository.incident_facts(window[0], window[1]) if window else []
    return impact(found, previous, facts, repository.list_episodes(), now)


@router.get(
    "/policy/suggestions",
    response_model=PolicySuggestions,
    summary="Per-host confirmation-threshold suggestions, read-only",
)
def policy_suggestions(repository: RepositoryDep) -> PolicySuggestions:
    policy = repository.current_policy()
    records = repository.feedback_evidence()
    suggestions = suggestions_for_hosts(records, policy.policy.confirm_threshold, policy.policy.host_overrides)

    evidence_from = min((record.labelled_at for record in records), default=None)
    evidence_to = max((record.labelled_at for record in records), default=None)

    fingerprint = None
    if records:
        digest = hashlib.sha256()
        for record in sorted(records, key=lambda r: (r.verdict_id, r.revision)):
            digest.update(f"{record.verdict_id}:{record.revision}".encode())
        fingerprint = digest.hexdigest()

    return PolicySuggestions(
        policy_version=policy.version,
        computed_at=datetime.now(timezone.utc),
        evidence_from=evidence_from,
        evidence_to=evidence_to,
        feedback_revision_fingerprint=fingerprint,
        suggestions=[HostSuggestionOut(**vars(suggestion)) for suggestion in suggestions],
    )


@router.put(
    "/policy",
    response_model=Policy,
    responses={409: {"model": ErrorResponse}},
    summary="Save a new policy version; applies from the next submit",
)
def update_policy(update: PolicyUpdate, actor: ThresholdWriterDep, repository: RepositoryDep) -> Policy:
    document = PolicyDocument.model_validate(update.model_dump(include=set(PolicyDocument.model_fields)))
    try:
        return repository.save_policy(document, expected_version=update.expected_version, actor=actor, reason=update.reason)
    except PolicyConflict as conflict:
        current = conflict.current
        raise ConflictError(
            f"Policy is now at version {current.version}, saved by {current.changed_by_name}",
            current=current.model_dump(mode="json"),
        ) from None
