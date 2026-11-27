"""
Grouping flags into incidents: one open incident per host and
simulated flag (injected demo flags never merge into a real incident). Pure functions, so
the rule is tested without storage, and both repositories apply it the same way.

A model flags a host every cadence while a breach is coming, so without this
every repeat was a new alert: a new notification, a new RCA, another thing to
acknowledge. Now a flag either opens an incident, escalates it (something an
on-call engineer should hear about again), or is a repeat (it only counts).

An incident closes on its own after a quiet period with no flags, or when a
person resolves it. The next flag after that opens a new one, so a recurrence
still alerts.
"""

import uuid
from datetime import datetime, timedelta

from app.schemas import Incident, IncidentEvent, JudgeResult

# A score this far above the one last notified about is worth saying again.
ESCALATION_SCORE_STEP = 0.1


def _quiet_since(incident: Incident) -> datetime:
    """A reopened incident is quiet from the reopen, not from a flag that may be hours old."""
    return max(incident.last_flag_at, incident.reopened_at or incident.last_flag_at)


def is_quiet(incident: Incident, now: datetime, quiet: timedelta) -> bool:
    return incident.status == "open" and _quiet_since(incident) < now - quiet


def close_quietly(incident: Incident, quiet: timedelta) -> Incident:
    """Resolved by silence: as of the end of its quiet period, not as of whenever someone looked."""
    return incident.model_copy(
        update={"status": "resolved", "resolution": "quiet", "resolved_at": _quiet_since(incident) + quiet}
    )


def _escalates(incident: Incident, result: JudgeResult) -> bool:
    score = result.score if result.score is not None else result.confidence
    return (
        # It became worth acting on.
        (result.verdict == "confirmed" and incident.severity == "inconclusive")
        # Another model sees it too, e.g. detection seeing the breach prediction forecast.
        or result.source_service not in incident.sources
        # Markedly worse than when people were last told.
        or score >= incident.notified_score + ESCALATION_SCORE_STEP
    )


def advance(open_incident: Incident | None, result: JudgeResult) -> tuple[Incident, IncidentEvent]:
    """
    The incident a new verdict belongs to after it lands, and what it did to it.

    `open_incident` is the host's open incident of the verdict's kind, already closed by the caller if
    it went quiet: a quiet one is passed as None, so the verdict opens a new one.
    """
    score = result.score if result.score is not None else result.confidence
    confirmed = result.verdict == "confirmed"

    if open_incident is None:
        return (
            Incident(
                id=uuid.uuid4(),
                host=result.host,
                status="open",
                severity=result.verdict,
                opened_at=result.created_at,
                last_flag_at=result.created_at,
                confirmed_at=result.created_at if confirmed else None,
                flag_count=1,
                peak_score=score,
                notified_score=score,
                sources=[result.source_service],
                lead_verdict_id=result.id,
                simulated=result.simulated,
                first_observed_at=result.observed_at,
                last_observed_at=result.observed_at,
            ),
            "opened",
        )

    event: IncidentEvent = "escalated" if _escalates(open_incident, result) else "repeat"
    incident = open_incident
    update = {
        "last_flag_at": max(incident.last_flag_at, result.created_at),
        "flag_count": incident.flag_count + 1,
        "peak_score": max(incident.peak_score, score),
        "sources": incident.sources
        if result.source_service in incident.sources
        else [*incident.sources, result.source_service],
    }
    if result.observed_at is not None:
        first, last = incident.first_observed_at, incident.last_observed_at
        update |= {
            "first_observed_at": min(first, result.observed_at) if first else result.observed_at,
            "last_observed_at": max(last, result.observed_at) if last else result.observed_at,
        }
    if confirmed and incident.severity == "inconclusive":
        update |= {"severity": "confirmed", "confirmed_at": result.created_at}
    if event == "escalated":
        update["notified_score"] = max(incident.notified_score, score)
        # The lead verdict is what an RCA was run on: the newest that mattered,
        # but a confirmed one isn't displaced by a later inconclusive one.
        if confirmed or incident.severity == "inconclusive":
            update["lead_verdict_id"] = result.id
    return incident.model_copy(update=update), event
