"""
The notifier worker: turns what happens in Sentinel into in-app notifications
for the users who asked to hear about it. Run as its own container from the
gateway's image (`python -m app.notifier`), so a burst of work never slows the
API down; it shares the gateway's database because notifications are about
users, and the gateway owns the users.

Four sources, each read past a stored cursor so a restart loses nothing:

- verdicts, from the judge (`GET /verdicts?after=`): alert.confirmed, alert.inconclusive,
  for a verdict that opened or escalated its host's incident; a repeat is silent
- policy versions, from the judge (`GET /policy/history`): threshold.changed
- acknowledgements, from the gateway's own audit log: alert.acknowledged
- assignments, the same way: alert.assigned, to the assignee only

Fan-out is exactly-once: the inbox rows, their delivery rows and the cursor
commit in one transaction, the cursor row is locked for it (so two workers
take turns), and the deliveries primary key turns a replayed batch into a
no-op. Recipients are re-checked on every send: active, subscribed, and their
current role still allows the event.

Email is deferred (SCRUM-188): no email deliveries are recorded until a mail
service is chosen. The schema and the preferences already carry the channel.
"""

import logging
import time
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import delete, select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import config
from app.db import SessionLocal
from app.models import AuditEvent, Notification, NotificationDelivery, NotifierCursor, User, UserPreferences
from app.preferences import allowed_events, effective

logger = logging.getLogger("notifier")

BATCH = 500
_ZERO_ID = "00000000-0000-0000-0000-000000000000"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _lock_cursor(db: Session, name: str, initial: Callable[[], str]) -> NotifierCursor:
    """The source's cursor, locked until commit. A first run starts from
    `initial`, so a new install doesn't replay history into everyone's inbox."""
    cursor = db.scalar(select(NotifierCursor).where(NotifierCursor.name == name).with_for_update())
    if cursor is None:
        db.execute(insert(NotifierCursor).values(name=name, position=initial()).on_conflict_do_nothing())
        cursor = db.scalar(select(NotifierCursor).where(NotifierCursor.name == name).with_for_update())
    return cursor


def recipients(db: Session, event: str, *, exclude: set[str] = frozenset()) -> list[User]:
    """Active users subscribed to `event` in-app whose current role allows it.

    ponytail: loads every active user per event; fine for a team-sized user
    table. Filter in SQL on the jsonb document if it grows to thousands.
    """
    rows = db.execute(select(User, UserPreferences).outerjoin(UserPreferences).where(User.is_active))
    chosen = []
    for user, row in rows:
        prefs = effective(user, row).notifications
        if str(user.id) in exclude or not prefs.channels.in_app:
            continue
        if event in prefs.events and event in allowed_events(user.role):
            chosen.append(user)
    return chosen


def deliver(db: Session, users: list[User], *, event: str, subject_id: str, title: str, body: str, link: str) -> int:
    """One inbox item per user who hasn't had this subject yet. Doesn't commit:
    the caller commits it with the cursor."""
    created = 0
    for user in users:
        claimed = db.execute(
            insert(NotificationDelivery)
            .values(user_id=user.id, event=event, subject_id=subject_id, channel="in_app", status="sent", sent_at=_now())
            .on_conflict_do_nothing()
            .returning(NotificationDelivery.user_id)
        ).first()
        if claimed:
            db.add(
                Notification(
                    id=uuid.uuid4(), user_id=user.id, event=event, subject_id=subject_id, title=title, body=body, link=link
                )
            )
            created += 1
    return created


# A new install starts from when the worker started, not from its first pass
# that succeeds: until the gateway has migrated and the judge answers, passes
# fail, and whatever happened meanwhile must still be delivered.
_STARTED = _now()


def _settled(created_at: datetime) -> bool:
    return created_at <= _now() - timedelta(seconds=config.NOTIFIER_SETTLE_S)


def fan_out_verdicts(db: Session, judge: httpx.Client) -> int:
    cursor = _lock_cursor(db, "verdicts", lambda: f"{_STARTED.isoformat()},{_ZERO_ID}")
    verdicts = judge.get("/verdicts", params={"after": cursor.position, "limit": BATCH})
    verdicts.raise_for_status()
    created = 0
    for verdict in verdicts.json():
        if not _settled(datetime.fromisoformat(verdict["created_at"])):
            break  # this one and everything after it waits for the next poll
        cursor.position = f"{verdict['created_at']},{verdict['id']}"
        # A repeat of an open incident is the same alert again: nobody hears about it.
        if verdict.get("incident_event") == "repeat":
            continue
        # Its host was snoozed when it landed, and it was not a confirmed alert breaking through.
        if verdict.get("muted"):
            continue
        confirmed = verdict["verdict"] == "confirmed"
        escalated = verdict.get("incident_event") == "escalated"
        event = "alert.confirmed" if confirmed else "alert.inconclusive"
        heading = "Alert escalated" if escalated else "Alert confirmed" if confirmed else "Inconclusive alert"
        created += deliver(
            db,
            recipients(db, event),
            event=event,
            subject_id=verdict["id"],
            title=f"{heading} on {verdict['host']}",
            body=verdict["reason"],
            link=f"/judge/{verdict['id']}",
        )
    db.commit()
    return created


def fan_out_policy(db: Session, judge: httpx.Client) -> int:
    def current_version() -> str:
        policy = judge.get("/policy")
        policy.raise_for_status()
        return str(policy.json()["version"])

    cursor = _lock_cursor(db, "policy", current_version)
    # ponytail: one page of 100; more changes than that inside one poll would be skipped.
    history = judge.get("/policy/history", params={"limit": 100})
    history.raise_for_status()
    created = 0
    for version in sorted((p for p in history.json() if p["version"] > int(cursor.position)), key=lambda p: p["version"]):
        if version["changed_by"] is not None:  # the system seed tells nobody anything
            created += deliver(
                db,
                recipients(db, "threshold.changed", exclude={version["changed_by"]}),
                event="threshold.changed",
                subject_id=str(version["version"]),
                title=f"Thresholds changed by {version['changed_by_name']}",
                body=f"Confirm threshold set to {version['policy']['confirm_threshold']} "
                f"(version {version['version']}): “{version['reason']}”",
                link="/thresholds",
            )
        cursor.position = str(version["version"])
    db.commit()
    return created


def fan_out_acknowledgements(db: Session, judge: httpx.Client) -> int:
    cursor = _lock_cursor(db, "acknowledgements", lambda: f"{_STARTED.isoformat()},{_ZERO_ID}")
    occurred_at, event_id = cursor.position.rsplit(",", 1)
    acks = db.scalars(
        select(AuditEvent)
        .where(
            AuditEvent.action == "alert.acknowledge",
            AuditEvent.outcome == "success",
            tuple_(AuditEvent.occurred_at, AuditEvent.id) > tuple_(datetime.fromisoformat(occurred_at), uuid.UUID(event_id)),
        )
        .order_by(AuditEvent.occurred_at, AuditEvent.id)
        .limit(BATCH)
    ).all()
    created = 0
    for ack in acks:
        if not _settled(ack.occurred_at):
            break
        verdict = judge.get(f"/verdicts/{ack.target_id}")
        what = f"{verdict.json()['host']}: {verdict.json()['reason']}" if verdict.is_success else "An alert"
        note = ack.detail.get("note")
        created += deliver(
            db,
            recipients(db, "alert.acknowledged", exclude={str(ack.actor_id)}),
            event="alert.acknowledged",
            subject_id=str(ack.id),
            title=f"Alert acknowledged by {ack.actor_username}",
            body=f"{what}{f' — “{note}”' if note else ''}",
            link=f"/judge/{ack.target_id}",
        )
        cursor.position = f"{ack.occurred_at.isoformat()},{ack.id}"
    db.commit()
    return created


def fan_out_assignments(db: Session, judge: httpx.Client) -> int:
    """One bell item for the person an incident was handed to. Not a subscription (so not in Settings):
    being handed an incident always reaches the assignee in-app, unless they are inactive, have in-app
    off, or assigned it to themselves."""
    cursor = _lock_cursor(db, "assignments", lambda: f"{_STARTED.isoformat()},{_ZERO_ID}")
    occurred_at, event_id = cursor.position.rsplit(",", 1)
    assigns = db.scalars(
        select(AuditEvent)
        .where(
            AuditEvent.action == "incident.assign",
            AuditEvent.outcome == "success",
            tuple_(AuditEvent.occurred_at, AuditEvent.id) > tuple_(datetime.fromisoformat(occurred_at), uuid.UUID(event_id)),
        )
        .order_by(AuditEvent.occurred_at, AuditEvent.id)
        .limit(BATCH)
    ).all()
    created = 0
    for assign in assigns:
        if not _settled(assign.occurred_at):
            break
        assignee_id = assign.detail.get("assignee_id")
        if assignee_id and assignee_id != str(assign.actor_id):
            row = db.execute(
                select(User, UserPreferences)
                .outerjoin(UserPreferences)
                .where(User.id == uuid.UUID(assignee_id), User.is_active)
            ).first()
            if row and effective(*row).notifications.channels.in_app:
                incident = judge.get(f"/incidents/{assign.target_id}")
                host = incident.json()["incident"]["host"] if incident.is_success else None
                what = f"{assign.actor_username} assigned you {host or 'an incident'}"
                created += deliver(
                    db,
                    [row[0]],
                    event="alert.assigned",
                    subject_id=str(assign.id),
                    title=what,
                    body=assign.detail.get("note") or "",
                    link=f"/judge/incidents/{assign.target_id}",
                )
        cursor.position = f"{assign.occurred_at.isoformat()},{assign.id}"
    db.commit()
    return created


def purge(db: Session) -> None:
    """Inbox items, and their delivery keys, older than the retention window."""
    cutoff = _now() - timedelta(days=config.NOTIFICATION_RETENTION_DAYS)
    db.execute(delete(Notification).where(Notification.created_at < cutoff))
    db.execute(delete(NotificationDelivery).where(NotificationDelivery.created_at < cutoff))
    db.commit()


SOURCES = (fan_out_verdicts, fan_out_policy, fan_out_acknowledgements, fan_out_assignments)


def run_once(judge: httpx.Client) -> int:
    """One pass over every source. A source that fails (the judge is down, say)
    is rolled back and retried on the next pass; the others still run."""
    created = 0
    for source in SOURCES:
        with SessionLocal() as db:
            try:
                created += source(db, judge)
            except Exception:
                db.rollback()
                logger.exception("Notifier source %s failed; retrying next poll", source.__name__)
    return created


def main(*, once: bool = False) -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    # httpx logs every request at INFO: three lines a poll, forever.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logger.info("Notifier polling %s every %ss", config.JUDGE_URL, config.NOTIFIER_POLL_S)
    last_purge = 0.0
    with httpx.Client(base_url=config.JUDGE_URL, timeout=10.0) as judge:
        while True:
            created = run_once(judge)
            if created:
                logger.info("Delivered %d notification(s)", created)
            if time.monotonic() - last_purge > 3600:
                try:
                    with SessionLocal() as db:
                        purge(db)
                    last_purge = time.monotonic()
                except Exception:
                    logger.exception("Purging old notifications failed; retrying next poll")
            if once:
                return
            time.sleep(config.NOTIFIER_POLL_S)


if __name__ == "__main__":
    main()
