"""
The shift handover summary: what happened since the last handover, as one pure function of facts the
repository hands over. The counts are `response_totals`, the same rules the Report uses, so the two agree.
"""

import uuid
from datetime import datetime, timedelta

from app.domain.analytics import IncidentFact, response_totals
from app.schemas import Incident
from app.schemas.handover import HandoverSummary, OpenRow, ResolvedRow, SnoozedHost

DEFAULT_WINDOW = timedelta(hours=12)
MAX_LOOKBACK = timedelta(days=7)


def default_since(latest: datetime | None, now: datetime) -> datetime:
    """The newest handover's time, or 12 hours ago when there is none; never further back than a request may ask."""
    return max(latest or now - DEFAULT_WINDOW, now - MAX_LOOKBACK)


def check_since(since: datetime, now: datetime) -> None:
    """Raises ValueError when `since` is in the future or more than 7 days back."""
    if since > now:
        raise ValueError("since: must not be in the future")
    if since < now - MAX_LOOKBACK:
        raise ValueError("since: must be within the last 7 days")


def build_summary(
    since: datetime,
    until: datetime,
    facts: list[IncidentFact],
    open_incidents: list[Incident],
    comments: dict[uuid.UUID, tuple[str, str | None]],
    resolved: list[tuple[Incident, str | None]],
    snoozes: list[SnoozedHost],
) -> HandoverSummary:
    """`open_incidents` and `resolved` are real incidents only; `resolved` pairs each with its current label (None: none)."""
    rows = [
        OpenRow(
            incident_id=i.id,
            host=i.host,
            severity=i.severity,
            opened_at=i.opened_at,
            owner_name=i.acknowledgement.by_name if i.acknowledgement else None,
            snooze=i.snooze,
            last_comment=comments.get(i.id, (None, None))[0],
            last_comment_by=comments.get(i.id, (None, None))[1],
        )
        for i in open_incidents
    ]
    # Confirmed first, then the ones nobody owns, then the oldest.
    rows.sort(key=lambda r: (r.severity != "confirmed", r.owner_name is not None, r.opened_at))
    done = [
        ResolvedRow(
            incident_id=i.id,
            host=i.host,
            severity=i.severity,
            resolved_at=i.resolved_at,
            resolution=i.resolution,
            resolved_by_name=i.resolved_by_name,
            label=label,
        )
        for i, label in resolved
        if i.resolved_at is not None and i.resolution is not None and since <= i.resolved_at < until
    ]
    done.sort(key=lambda r: r.resolved_at, reverse=True)
    return HandoverSummary(
        since=since,
        until=until,
        totals=response_totals(facts),
        open=rows,
        resolved=done,
        snoozed=sorted(snoozes, key=lambda s: s.until),
    )
