"""
An incident's activity: the union of what people did (stored events) and facts other tables already
hold (the flags, the label's revisions, a quiet close). Deriving the second kind means an old incident
has its system history without a back-fill, and a label is never stored twice. Pure, so the ordering
and every derived rule are tested without storage.
"""

from app.schemas import ActivityEntry, ActivityKind, FeedbackHistoryEntry, Incident, JudgeResult, StoredEvent

# Entries at the same instant come out in this order.
ORDER: tuple[ActivityKind, ...] = (
    "opened",
    "confirmed",
    "escalated",
    "labelled",
    "went_quiet",
    "acknowledged",
    "unacknowledged",
    "assigned",
    "commented",
    "resolved",
    "reopened",
    "snoozed",
    "unsnoozed",
)


def entry_of(event: StoredEvent) -> ActivityEntry:
    """A stored row as the entry the API serves: its id is the row's uuid."""
    return ActivityEntry(
        id=str(event.id), kind=event.kind, at=event.at, actor_name=event.actor_name, note=event.note, meta=event.meta
    )


def timeline(
    incident: Incident, verdicts: list[JudgeResult], labels: list[FeedbackHistoryEntry], events: list[StoredEvent]
) -> list[ActivityEntry]:
    """Every entry, oldest first; ties broken by the order of `ORDER`.

    `verdicts` are the incident's, oldest first; `labels` are the revisions of the verdict the label lives on."""
    entries: list[ActivityEntry] = []
    if verdicts:
        first = verdicts[0]
        entries.append(
            ActivityEntry(
                id=f"opened:{first.id}",
                kind="opened",
                at=incident.opened_at,
                meta={"source": first.source_service, "score": first.score, "severity": first.verdict},
            )
        )
    if incident.confirmed_at is not None and incident.confirmed_at > incident.opened_at:
        entries.append(ActivityEntry(id=f"confirmed:{incident.id}", kind="confirmed", at=incident.confirmed_at))
    for verdict in verdicts:
        # The verdict that confirmed the incident is "confirmed", not also "escalated".
        if verdict.incident_event == "escalated" and verdict.created_at != incident.confirmed_at:
            entries.append(
                ActivityEntry(
                    id=f"escalated:{verdict.id}",
                    kind="escalated",
                    at=verdict.created_at,
                    meta={"source": verdict.source_service, "score": verdict.score},
                )
            )
    for label in labels:
        entries.append(
            ActivityEntry(
                id=f"labelled:{label.revision}",
                kind="labelled",
                at=label.created_at,
                actor_name=label.actor_name,
                note=label.note,
                meta={"label": label.label, "basis": label.basis},
            )
        )
    if incident.resolution == "quiet" and incident.resolved_at is not None:
        entries.append(ActivityEntry(id=f"went_quiet:{incident.id}", kind="went_quiet", at=incident.resolved_at))
    entries.extend(entry_of(e) for e in events)
    return sorted(entries, key=lambda e: (e.at, ORDER.index(e.kind)))
