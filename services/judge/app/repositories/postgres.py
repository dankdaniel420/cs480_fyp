from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import case, delete, func, or_, select, text, tuple_, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.core.security import Actor
from app.db.session import get_session_factory
from app.domain.analytics import IncidentFact
from app.domain.episodes import Observation, track
from app.domain.feedback import is_same_revision
from app.domain.incidents import advance, close_quietly, is_quiet
from app.domain.metrics import AlertRecord
from app.domain.snooze import breaks_through
from app.domain.suggestions import LabelledVerdict, ScoredVerdict, labelled_incidents
from app.models import (
    BreachEpisodeRow,
    HandoverRow,
    HostSnoozeRow,
    IncidentEventRow,
    IncidentRow,
    JudgePolicyRow,
    JudgeResultRow,
    VerdictFeedbackRevisionRow,
    VerdictFeedbackRow,
)
from app.repositories.base import OpenIncidentExists, PolicyConflict
from app.repositories.memory import seed_policy
from app.schemas import (
    Acknowledgement,
    Episode,
    FeedbackHistoryEntry,
    FeedbackRecord,
    Incident,
    IncidentStatus,
    JudgeResult,
    Outcome,
    Policy,
    PolicyDocument,
    Snooze,
    StoredEvent,
    VerdictState,
)
from app.schemas.handover import Handover, HandoverSummary, SnoozedHost

logger = logging.getLogger(__name__)


def _acknowledgement(row: JudgeResultRow | IncidentRow) -> Acknowledgement | None:
    if row.acknowledged_at is None:
        return None
    return Acknowledgement(
        by=row.acknowledged_by, by_name=row.acknowledged_by_name, at=row.acknowledged_at, note=row.acknowledgement_note
    )


def _ack_columns(acknowledgement: Acknowledgement | None) -> dict:
    return {
        "acknowledged_at": acknowledgement.at if acknowledgement else None,
        "acknowledged_by": acknowledgement.by if acknowledgement else None,
        "acknowledged_by_name": acknowledgement.by_name if acknowledgement else None,
        "acknowledgement_note": acknowledgement.note if acknowledgement else None,
    }


def _result(row: JudgeResultRow) -> JudgeResult:
    return JudgeResult.model_validate(row).model_copy(update={"acknowledgement": _acknowledgement(row)})


def _event_row(
    incident_id: uuid.UUID,
    kind: str,
    *,
    actor: Actor | None,
    at: datetime | None = None,
    note: str | None = None,
    meta: dict | None = None,
) -> IncidentEventRow:
    """An event on the incident, by `actor` (None: the judge itself); `at` is the transaction's now() unless given."""
    return IncidentEventRow(
        id=uuid.uuid4(),
        incident_id=incident_id,
        kind=kind,
        at=at or func.now(),
        actor_id=actor.id if actor else None,
        actor_name=actor.name if actor else None,
        note=note,
        meta=meta or {},
    )


def _incident(row: IncidentRow) -> Incident:
    return Incident.model_validate(row).model_copy(update={"acknowledgement": _acknowledgement(row)})


def _incident_columns(incident: Incident) -> dict:
    # `snooze` is the host's, filled on read: it is not a column.
    return {**incident.model_dump(exclude={"acknowledgement", "snooze"}), **_ack_columns(incident.acknowledgement)}


def _with_snoozes(session, incidents: list[Incident]) -> list[Incident]:
    """The incidents with their host's active snooze filled in: one query for all of them."""
    hosts = {i.host for i in incidents}
    if not hosts:
        return incidents
    rows = session.scalars(select(HostSnoozeRow).where(HostSnoozeRow.host.in_(hosts), HostSnoozeRow.until > func.now()))
    snoozes = {row.host: Snooze.model_validate(row) for row in rows}
    return [i.model_copy(update={"snooze": snoozes.get(i.host)}) for i in incidents]


def _handover(row: HandoverRow) -> Handover:
    return Handover(
        id=row.id,
        created_at=row.created_at,
        by_id=row.by_id,
        by_name=row.by_name,
        since=row.since,
        note=row.note,
        summary=HandoverSummary.model_validate(row.summary),
    )


def _policy(row: JudgePolicyRow) -> Policy:
    return Policy(
        version=row.version,
        policy=PolicyDocument.model_validate(row.policy),
        changed_by=row.changed_by,
        changed_by_name=row.changed_by_name,
        reason=row.reason,
        created_at=row.created_at,
    )


def _episode_columns(episode: Episode) -> dict:
    """The row's columns: the warning's forecast as JSON, the rest as they are."""
    columns = episode.model_dump()
    columns["warning_forecast"] = episode.warning_forecast.model_dump(mode="json") if episode.warning_forecast else None
    return columns


def _site_of(host_column):
    """domain.analytics.site_of in SQL: the host's second label, "unknown" when it has none."""
    return func.coalesce(func.nullif(func.split_part(host_column, ".", 2), ""), "unknown")


def _quiet_since():
    """domain.incidents._quiet_since in SQL: the later of the last flag and the reopen."""
    return func.greatest(IncidentRow.last_flag_at, func.coalesce(IncidentRow.reopened_at, IncidentRow.last_flag_at))


def _latest_feedback(column):
    """One column of an incident's current label, which is the newest any of its verdicts carries."""
    return (
        select(column)
        .join(JudgeResultRow, JudgeResultRow.id == VerdictFeedbackRow.verdict_id)
        .where(JudgeResultRow.incident_id == IncidentRow.id)
        .order_by(VerdictFeedbackRow.updated_at.desc())
        .limit(1)
        .correlate(IncidentRow)
        .scalar_subquery()
    )


def _latest_label():
    return _latest_feedback(VerdictFeedbackRow.label)


class PostgresJudgeResultRepository:
    """Verdicts in Postgres — the judge's own database, no other service's."""

    def add(self, result: JudgeResult) -> JudgeResult:
        with get_session_factory()() as session:
            session.add(
                JudgeResultRow(**result.model_dump(exclude={"acknowledgement"}), **_ack_columns(result.acknowledgement))
            )
            session.commit()
        return result

    def record(self, result: JudgeResult, *, quiet: timedelta) -> JudgeResult:
        with get_session_factory()() as session:
            # One host and kind (real or simulated) at a time for the whole read-decide-write; the partial
            # unique index on open incidents is the backstop.
            session.execute(
                text("SELECT pg_advisory_xact_lock(hashtext(:key)::bigint)"),
                {"key": f"incident:{result.host}:{result.simulated}"},
            )
            row = session.scalars(
                select(IncidentRow)
                .where(IncidentRow.host == result.host, IncidentRow.simulated == result.simulated, IncidentRow.status == "open")
                .with_for_update()
            ).first()
            current = _incident(row) if row else None
            if current and is_quiet(current, datetime.now(timezone.utc), quiet):
                for column, value in _incident_columns(close_quietly(current, quiet)).items():
                    setattr(row, column, value)
                session.flush()
                current = None
            incident, event = advance(current, result)
            if current is None:
                session.add(IncidentRow(**_incident_columns(incident)))
            else:
                for column, value in _incident_columns(incident).items():
                    setattr(row, column, value)
            session.flush()
            muted = False
            snooze = session.get(HostSnoozeRow, result.host)
            if snooze is not None and snooze.until > datetime.now(timezone.utc):
                if breaks_through(result, event, current.severity if current else None):
                    # A real problem ends the snooze and notifies as usual.
                    session.delete(snooze)
                    session.add(_event_row(incident.id, "unsnoozed", actor=None, meta={"cause": "confirmed_alert"}))
                else:
                    muted = True
            stored = result.model_copy(
                update={
                    "incident_id": incident.id,
                    "incident_event": event,
                    "acknowledgement": incident.acknowledgement,
                    "muted": muted,
                }
            )
            session.add(
                JudgeResultRow(**stored.model_dump(exclude={"acknowledgement"}), **_ack_columns(stored.acknowledgement))
            )
            session.commit()
            return stored

    def close_quiet_incidents(self, quiet: timedelta) -> None:
        with get_session_factory()() as session:
            session.execute(
                update(IncidentRow)
                .where(IncidentRow.status == "open", _quiet_since() < datetime.now(timezone.utc) - quiet)
                .values(status="resolved", resolution="quiet", resolved_at=_quiet_since() + quiet)
            )
            session.commit()

    def list_incidents(
        self, limit: int, status: IncidentStatus | None = None, simulated: bool | None = None, include_reset: bool = False
    ) -> list[Incident]:
        query = select(IncidentRow).order_by(IncidentRow.last_flag_at.desc()).limit(limit)
        if not include_reset:
            query = query.where(IncidentRow.reset_at.is_(None))
        if status is not None:
            query = query.where(IncidentRow.status == status)
        if simulated is not None:
            query = query.where(IncidentRow.simulated == simulated)
        with get_session_factory()() as session:
            return _with_snoozes(session, [_incident(row) for row in session.scalars(query)])

    def get_incident(self, incident_id: uuid.UUID, include_reset: bool = False) -> Incident | None:
        with get_session_factory()() as session:
            row = session.get(IncidentRow, incident_id)
            if row is None or not (include_reset or row.reset_at is None):
                return None
            return _with_snoozes(session, [_incident(row)])[0]

    def reset_simulated(self) -> tuple[list[uuid.UUID], int]:
        with get_session_factory()() as session:
            # One statement per table inside one transaction; now() is the transaction's start.
            incidents = session.execute(
                update(IncidentRow)
                .where(IncidentRow.simulated.is_(True), IncidentRow.reset_at.is_(None))
                .values(
                    reset_at=text("now()"),
                    resolution=case((IncidentRow.status == "open", "manual"), else_=IncidentRow.resolution),
                    resolved_at=case((IncidentRow.status == "open", text("now()")), else_=IncidentRow.resolved_at),
                    resolved_by_name=case((IncidentRow.status == "open", "Demo reset"), else_=IncidentRow.resolved_by_name),
                    status="resolved",
                )
            )
            ids = session.scalars(
                update(JudgeResultRow)
                .where(JudgeResultRow.simulated.is_(True), JudgeResultRow.reset_at.is_(None))
                .values(reset_at=text("now()"))
                .returning(JudgeResultRow.id)
            ).all()
            # A snooze set on a simulated incident is demo state too: a replay on that host starts unmuted.
            session.execute(delete(HostSnoozeRow).where(HostSnoozeRow.simulated.is_(True)))
            session.commit()
            return list(ids), incidents.rowcount

    def incident_verdicts(self, incident_id: uuid.UUID) -> list[JudgeResult]:
        with get_session_factory()() as session:
            rows = session.scalars(
                select(JudgeResultRow)
                .where(JudgeResultRow.incident_id == incident_id)
                .order_by(JudgeResultRow.created_at, JudgeResultRow.id)
            )
            return [_result(row) for row in rows]

    def resolve_incident(self, incident_id: uuid.UUID, *, actor: Actor, note: str | None = None) -> Incident | None:
        with get_session_factory()() as session:
            changed = session.scalars(
                update(IncidentRow)
                .where(IncidentRow.id == incident_id, IncidentRow.status == "open", IncidentRow.reset_at.is_(None))
                .values(status="resolved", resolution="manual", resolved_at=text("now()"), resolved_by_name=actor.name)
                .returning(IncidentRow.id)
            ).all()
            if changed:
                session.add(_event_row(incident_id, "resolved", actor=actor, note=note))
            session.commit()
        return self.get_incident(incident_id)

    def add_comment(self, incident_id: uuid.UUID, *, actor: Actor, text: str) -> StoredEvent | None:
        with get_session_factory()() as session:
            incident = session.get(IncidentRow, incident_id)
            if incident is None or incident.reset_at is not None:
                return None
            row = _event_row(incident_id, "commented", actor=actor, note=text)
            session.add(row)
            session.commit()
            session.refresh(row)
            return StoredEvent.model_validate(row)

    def snooze_host(self, incident_id: uuid.UUID, *, hours: int, reason: str, actor: Actor) -> Incident | None:
        with get_session_factory()() as session:
            row = session.get(IncidentRow, incident_id)
            if row is None or row.reset_at is not None:
                return None
            now = datetime.now(timezone.utc)
            until = now + timedelta(hours=hours)
            values = {
                "until": until,
                "reason": reason,
                "by_id": actor.id,
                "by_name": actor.name,
                "created_at": now,
                "simulated": row.simulated,
            }
            session.execute(
                insert(HostSnoozeRow)
                .values(host=row.host, **values)
                .on_conflict_do_update(index_elements=["host"], set_=values)
            )
            session.add(_event_row(incident_id, "snoozed", actor=actor, at=now, note=reason, meta={"until": until.isoformat()}))
            session.commit()
        return self.get_incident(incident_id)

    def unsnooze_host(self, incident_id: uuid.UUID, *, actor: Actor) -> Incident | None:
        with get_session_factory()() as session:
            row = session.get(IncidentRow, incident_id)
            if row is None or row.reset_at is not None:
                return None
            ended = session.scalars(
                delete(HostSnoozeRow).where(HostSnoozeRow.host == row.host).returning(HostSnoozeRow.until)
            ).first()
            # A row past its end was not a snooze any more: removing it is housekeeping, not an action.
            if ended is not None and ended > datetime.now(timezone.utc):
                session.add(_event_row(incident_id, "unsnoozed", actor=actor, meta={"cause": "manual"}))
            session.commit()
        return self.get_incident(incident_id)

    def reopen_incident(self, incident_id: uuid.UUID, *, actor: Actor, reason: str) -> Incident | None:
        with get_session_factory()() as session:
            row = session.get(IncidentRow, incident_id)
            if row is None or row.reset_at is not None:
                return None
            # The same per-host lock as record(), so a flag and a reopen cannot both open the host.
            session.execute(
                text("SELECT pg_advisory_xact_lock(hashtext(:key)::bigint)"),
                {"key": f"incident:{row.host}:{row.simulated}"},
            )
            session.refresh(row, with_for_update=True)
            if row.status == "open":
                return _incident(row)
            other = session.scalars(
                select(IncidentRow).where(
                    IncidentRow.host == row.host, IncidentRow.simulated == row.simulated, IncidentRow.status == "open"
                )
            ).first()
            if other is not None:
                raise OpenIncidentExists(_incident(other))
            row.status, row.resolved_at, row.resolution, row.resolved_by_name = "open", None, None, None
            row.reopened_at = func.now()
            session.add(_event_row(incident_id, "reopened", actor=actor, note=reason))
            session.commit()
        return self.get_incident(incident_id)

    def list(
        self,
        limit: int,
        state: VerdictState | None = None,
        after: tuple[datetime, uuid.UUID] | None = None,
        simulated: bool | None = None,
        include_reset: bool = False,
    ) -> list[JudgeResult]:
        query = select(JudgeResultRow).limit(limit)
        if not include_reset:
            query = query.where(JudgeResultRow.reset_at.is_(None))
        if after is None:
            query = query.order_by(JudgeResultRow.created_at.desc())
        else:
            key = tuple_(JudgeResultRow.created_at, JudgeResultRow.id)
            query = query.where(key > tuple_(*after)).order_by(JudgeResultRow.created_at, JudgeResultRow.id)
        if state == "open":
            query = query.where(JudgeResultRow.acknowledged_at.is_(None))
        elif state == "acknowledged":
            query = query.where(JudgeResultRow.acknowledged_at.is_not(None))
        if simulated is not None:
            query = query.where(JudgeResultRow.simulated == simulated)
        with get_session_factory()() as session:
            return [_result(row) for row in session.scalars(query)]

    def get(self, result_id: uuid.UUID, include_reset: bool = False) -> JudgeResult | None:
        with get_session_factory()() as session:
            row = session.get(JudgeResultRow, result_id)
            return _result(row) if row and (include_reset or row.reset_at is None) else None

    def _set_acknowledgement(self, result_id: uuid.UUID, decide, actor: Actor) -> JudgeResult | None:
        """Set the verdict's acknowledgement to `decide(current)`, with its whole
        incident's, in one transaction holding the incident (or verdict) row.
        When that changes who owns it, the incident gets an event in the same transaction."""
        with get_session_factory()() as session:
            verdict = session.get(JudgeResultRow, result_id)
            if verdict is None or verdict.reset_at is not None:
                return None
            # The incident row first, before any verdict row: two people on
            # different verdicts of one incident then queue on it, not deadlock.
            incident = session.get(IncidentRow, verdict.incident_id, with_for_update=True) if verdict.incident_id else None
            if incident is None:
                session.refresh(verdict, with_for_update=True)
            before = _acknowledgement(incident or verdict)
            after = decide(before)
            columns = _ack_columns(after)
            if incident is not None:
                if before is None and after is not None:
                    session.add(_event_row(incident.id, "acknowledged", actor=actor, at=after.at, note=after.note))
                elif before is not None and after is None:
                    session.add(_event_row(incident.id, "unacknowledged", actor=actor))
            if incident is not None:
                session.execute(update(IncidentRow).where(IncidentRow.id == incident.id).values(**columns))
                session.execute(update(JudgeResultRow).where(JudgeResultRow.incident_id == incident.id).values(**columns))
            session.execute(update(JudgeResultRow).where(JudgeResultRow.id == result_id).values(**columns))
            session.commit()
        return self.get(result_id)

    def acknowledge(self, result_id: uuid.UUID, *, actor: Actor, note: str | None) -> JudgeResult | None:
        acknowledgement = Acknowledgement(by=actor.id, by_name=actor.name, at=datetime.now(timezone.utc), note=note)
        # First one wins: the row lock serialises racers, and an existing acknowledgement stays.
        return self._set_acknowledgement(result_id, lambda current: current or acknowledgement, actor)

    def unacknowledge(self, result_id: uuid.UUID, *, actor: Actor) -> JudgeResult | None:
        return self._set_acknowledgement(result_id, lambda _: None, actor)

    def assign_incident(
        self, incident_id: uuid.UUID, *, actor: Actor, assignee_id: str, assignee_name: str, note: str | None
    ) -> Incident | None:
        with get_session_factory()() as session:
            incident = session.get(IncidentRow, incident_id, with_for_update=True)
            if incident is None or incident.reset_at is not None:
                return None
            if incident.status == "resolved":
                return _incident(incident)
            before = _acknowledgement(incident)
            owner = Acknowledgement(by=assignee_id, by_name=assignee_name, at=datetime.now(timezone.utc), note=note)
            columns = _ack_columns(owner)
            meta = {"assignee_id": assignee_id, "assignee_name": assignee_name, "from_name": before.by_name if before else None}
            session.add(_event_row(incident_id, "assigned", actor=actor, at=owner.at, note=note, meta=meta))
            session.execute(update(IncidentRow).where(IncidentRow.id == incident_id).values(**columns))
            session.execute(update(JudgeResultRow).where(JudgeResultRow.incident_id == incident_id).values(**columns))
            session.commit()
        return self.get_incident(incident_id)

    def active_snoozes(self) -> list[SnoozedHost]:
        with get_session_factory()() as session:
            rows = session.scalars(select(HostSnoozeRow).where(HostSnoozeRow.until > func.now()).order_by(HostSnoozeRow.until))
            return [SnoozedHost.model_validate(row, from_attributes=True) for row in rows]

    def resolved_incidents(self, start: datetime, end: datetime) -> list[tuple[Incident, str | None]]:
        query = select(IncidentRow, _latest_label().label("label")).where(
            IncidentRow.status == "resolved",
            IncidentRow.simulated.is_(False),
            IncidentRow.resolved_at >= start,
            IncidentRow.resolved_at < end,
        )
        with get_session_factory()() as session:
            return [(_incident(row), label) for row, label in session.execute(query)]

    def last_comments(self, incident_ids: list[uuid.UUID]) -> dict[uuid.UUID, tuple[str, str | None]]:
        if not incident_ids:
            return {}
        query = (
            select(IncidentEventRow.incident_id, IncidentEventRow.note, IncidentEventRow.actor_name)
            .where(IncidentEventRow.incident_id.in_(incident_ids), IncidentEventRow.kind == "commented")
            .order_by(IncidentEventRow.incident_id, IncidentEventRow.at.desc())
            .distinct(IncidentEventRow.incident_id)
        )
        with get_session_factory()() as session:
            return {incident_id: (note, name) for incident_id, note, name in session.execute(query)}

    def add_handover(self, *, actor: Actor, note: str, summary: HandoverSummary) -> Handover:
        row = HandoverRow(
            id=uuid.uuid4(),
            by_id=actor.id,
            by_name=actor.name,
            since=summary.since,
            note=note,
            summary=summary.model_dump(mode="json"),
        )
        with get_session_factory()() as session:
            session.add(row)
            session.commit()
            session.refresh(row)
            return _handover(row)

    def list_handovers(self, limit: int) -> list[Handover]:
        with get_session_factory()() as session:
            return [
                _handover(r) for r in session.scalars(select(HandoverRow).order_by(HandoverRow.created_at.desc()).limit(limit))
            ]

    def incident_events(self, incident_id: uuid.UUID) -> list[StoredEvent]:
        with get_session_factory()() as session:
            rows = session.scalars(
                select(IncidentEventRow)
                .where(IncidentEventRow.incident_id == incident_id)
                .order_by(IncidentEventRow.at, IncidentEventRow.id)
            )
            return [StoredEvent.model_validate(row) for row in rows]

    def current_policy(self) -> Policy:
        with get_session_factory()() as session:
            row = session.scalars(select(JudgePolicyRow).order_by(JudgePolicyRow.version.desc()).limit(1)).first()
            if row is None:
                seed = seed_policy()
                session.execute(
                    insert(JudgePolicyRow)
                    .values(
                        version=seed.version,
                        policy=seed.policy.model_dump(),
                        changed_by_name=seed.changed_by_name,
                        reason=seed.reason,
                    )
                    .on_conflict_do_nothing(index_elements=["version"])
                )
                session.commit()
                row = session.scalars(select(JudgePolicyRow).order_by(JudgePolicyRow.version.desc()).limit(1)).one()
            return _policy(row)

    def get_policy(self, version: int) -> Policy | None:
        self.current_policy()
        with get_session_factory()() as session:
            row = session.get(JudgePolicyRow, version)
            return _policy(row) if row else None

    def policy_history(self, limit: int, offset: int) -> list[Policy]:
        self.current_policy()
        with get_session_factory()() as session:
            rows = session.scalars(select(JudgePolicyRow).order_by(JudgePolicyRow.version.desc()).limit(limit).offset(offset))
            return [_policy(row) for row in rows]

    def save_policy(self, document: PolicyDocument, *, expected_version: int, actor: Actor, reason: str) -> Policy:
        current = self.current_policy()
        if current.version != expected_version:
            raise PolicyConflict(current)
        with get_session_factory()() as session:
            # Gapless versions: the primary key refuses a second save of the
            # same next version, so of two admins racing exactly one lands.
            row = JudgePolicyRow(
                version=expected_version + 1,
                policy=document.model_dump(),
                changed_by=actor.id,
                changed_by_name=actor.name,
                reason=reason,
            )
            session.add(row)
            try:
                session.commit()
            except IntegrityError:
                session.rollback()
                raise PolicyConflict(self.current_policy()) from None
            session.refresh(row)
            return _policy(row)

    def get_feedback(self, result_id: uuid.UUID) -> FeedbackRecord | None:
        with get_session_factory()() as session:
            row = session.get(VerdictFeedbackRow, result_id)
            return FeedbackRecord.model_validate(row) if row else None

    def upsert_feedback(
        self,
        result_id: uuid.UUID,
        *,
        label: str,
        note: str | None,
        actor: Actor,
        basis: str = "operator",
    ) -> FeedbackRecord:
        with get_session_factory()() as session:
            # Serialise every relabel of this verdict for the life of the
            # transaction. A read-then-write without this races; the unique
            # (verdict_id, revision) constraint is the backstop.
            session.execute(
                text("SELECT pg_advisory_xact_lock(hashtext(:key)::bigint)"),
                {"key": str(result_id)},
            )
            current_row = session.get(VerdictFeedbackRow, result_id)
            current = FeedbackRecord.model_validate(current_row) if current_row else None
            if is_same_revision(current, label=label, note=note, actor_id=actor.id, basis=basis):
                return current

            now = datetime.now(timezone.utc)
            revision = (current.revision + 1) if current else 1
            if current_row is None:
                current_row = VerdictFeedbackRow(
                    verdict_id=result_id,
                    label=label,
                    note=note,
                    basis=basis,
                    actor_id=actor.id,
                    actor_name=actor.name,
                    revision=revision,
                    created_at=now,
                    updated_at=now,
                )
                session.add(current_row)
            else:
                current_row.label = label
                current_row.note = note
                current_row.basis = basis
                current_row.actor_id = actor.id
                current_row.actor_name = actor.name
                current_row.revision = revision
                current_row.updated_at = now
            session.add(
                VerdictFeedbackRevisionRow(
                    id=uuid.uuid4(),
                    verdict_id=result_id,
                    revision=revision,
                    label=label,
                    note=note,
                    basis=basis,
                    actor_id=actor.id,
                    actor_name=actor.name,
                    created_at=now,
                )
            )
            session.commit()
            return FeedbackRecord.model_validate(current_row)

    def feedback_history(self, result_id: uuid.UUID) -> list[FeedbackHistoryEntry]:
        with get_session_factory()() as session:
            rows = session.scalars(
                select(VerdictFeedbackRevisionRow)
                .where(VerdictFeedbackRevisionRow.verdict_id == result_id)
                .order_by(VerdictFeedbackRevisionRow.revision)
            )
            return [FeedbackHistoryEntry.model_validate(row) for row in rows]

    def feedback_evidence(self) -> list[LabelledVerdict]:
        """Every labelled real incident with its current label and decision input (demo injections never tune thresholds)."""
        labelled = (
            select(JudgeResultRow.incident_id)
            .join(VerdictFeedbackRow, VerdictFeedbackRow.verdict_id == JudgeResultRow.id)
            .where(JudgeResultRow.incident_id.is_not(None))
        )
        with get_session_factory()() as session:
            rows = session.execute(
                select(
                    JudgeResultRow.id,
                    JudgeResultRow.incident_id,
                    JudgeResultRow.host,
                    JudgeResultRow.score,
                    VerdictFeedbackRow.label,
                    VerdictFeedbackRow.revision,
                    VerdictFeedbackRow.updated_at,
                    VerdictFeedbackRow.basis,
                )
                .outerjoin(VerdictFeedbackRow, VerdictFeedbackRow.verdict_id == JudgeResultRow.id)
                .where(or_(VerdictFeedbackRow.verdict_id.is_not(None), JudgeResultRow.incident_id.in_(labelled)))
                .where(JudgeResultRow.simulated.is_(False))
                .order_by(JudgeResultRow.created_at, JudgeResultRow.id)
            ).all()
            return labelled_incidents([ScoredVerdict(*row) for row in rows])

    def alert_evidence(self) -> list[AlertRecord]:
        """One per confirmed real incident, plus confirmed verdicts from before incidents."""
        with get_session_factory()() as session:
            # Before incidents: each confirmed verdict was its own alert.
            legacy = session.execute(
                select(JudgeResultRow.host, JudgeResultRow.created_at, VerdictFeedbackRow.label)
                .outerjoin(VerdictFeedbackRow, VerdictFeedbackRow.verdict_id == JudgeResultRow.id)
                .where(JudgeResultRow.verdict == "confirmed", JudgeResultRow.incident_id.is_(None))
            ).all()
            incidents = session.execute(
                select(IncidentRow.host, IncidentRow.confirmed_at, _latest_label().label("label")).where(
                    IncidentRow.confirmed_at.is_not(None), IncidentRow.simulated.is_(False)
                )
            ).all()
            return [AlertRecord(host=row.host, created_at=row.created_at, label=row.label) for row in legacy] + [
                AlertRecord(host=row.host, created_at=row.confirmed_at, label=row.label) for row in incidents
            ]

    def track_episodes(self, observations: list[Observation], *, source_id: str, horizon_h: int, flag_score: float) -> int:
        now = datetime.now(timezone.utc)
        with get_session_factory()() as session:
            # One batch at a time; the partial unique indexes are the backstop.
            session.execute(text("SELECT pg_advisory_xact_lock(hashtext('breach_episodes')::bigint)"))
            rows = session.scalars(select(BreachEpisodeRow).where(BreachEpisodeRow.host.in_({o.host for o in observations})))
            by_series: dict[tuple[str, str], list[Episode]] = {}
            for row in rows:
                by_series.setdefault((row.host, row.metric), []).append(Episode.model_validate(row))
            changed = [
                episode
                for obs in observations
                for episode in track(
                    by_series.get((obs.host, obs.metric), []),
                    obs,
                    source_id=source_id,
                    horizon_h=horizon_h,
                    flag_score=flag_score,
                    now=now,
                )
            ]
            for episode in changed:
                session.merge(BreachEpisodeRow(**_episode_columns(episode)))
            session.commit()
            return len(changed)

    def list_episodes(
        self,
        host: str | None = None,
        metric: str | None = None,
        outcome: Outcome | None = None,
        limit: int | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        site: str | None = None,
    ) -> list[Episode]:
        happened = func.coalesce(BreachEpisodeRow.breach_at, BreachEpisodeRow.predicted_at)
        # Not the stored forecast: a few KB each, served only by get_episode.
        listed = [column for column in BreachEpisodeRow.__table__.c if column.name != "warning_forecast"]
        query = select(*listed).order_by(happened.desc())
        if start is not None:
            query = query.where(happened >= start)
        if end is not None:
            query = query.where(happened < end)
        if site is not None:
            query = query.where(_site_of(BreachEpisodeRow.host) == site)
        for column, value in (
            (BreachEpisodeRow.host, host),
            (BreachEpisodeRow.metric, metric),
            (BreachEpisodeRow.outcome, outcome),
        ):
            if value is not None:
                query = query.where(column == value)
        with get_session_factory()() as session:
            return [Episode(**row._mapping) for row in session.execute(query.limit(limit))]

    def get_episode(self, episode_id: uuid.UUID) -> Episode | None:
        with get_session_factory()() as session:
            row = session.get(BreachEpisodeRow, episode_id)
            return Episode.model_validate(row) if row else None

    def forecast_verdicts(self, keys: list[tuple[str, str]]) -> dict[tuple[str, str], tuple[uuid.UUID, uuid.UUID | None]]:
        if not keys:
            return {}
        query = (
            select(JudgeResultRow.host, JudgeResultRow.source_id, JudgeResultRow.id, JudgeResultRow.incident_id)
            .where(
                JudgeResultRow.source_service == "forecasting",
                JudgeResultRow.reset_at.is_(None),
                tuple_(JudgeResultRow.host, JudgeResultRow.source_id).in_(keys),
            )
            .order_by(JudgeResultRow.created_at.desc(), JudgeResultRow.id)  # the oldest wins below
        )
        with get_session_factory()() as session:
            return {(host, source_id): (id_, incident_id) for host, source_id, id_, incident_id in session.execute(query)}

    def incident_facts(self, start: datetime, end: datetime) -> list[IncidentFact]:
        placed = func.coalesce(IncidentRow.confirmed_at, IncidentRow.opened_at)
        with get_session_factory()() as session:
            rows = session.execute(
                select(
                    IncidentRow,
                    _latest_label().label("label"),
                    _latest_feedback(VerdictFeedbackRow.basis).label("basis"),
                    _latest_feedback(VerdictFeedbackRow.updated_at).label("labelled_at"),
                ).where(IncidentRow.simulated.is_(False), placed >= start, placed < end)
            ).all()
            peaks: dict[uuid.UUID, dict[str, float]] = {}
            if rows:
                top = session.execute(
                    select(JudgeResultRow.incident_id, JudgeResultRow.source_service, func.max(JudgeResultRow.score))
                    .where(JudgeResultRow.incident_id.in_([r.IncidentRow.id for r in rows]), JudgeResultRow.score.is_not(None))
                    .group_by(JudgeResultRow.incident_id, JudgeResultRow.source_service)
                )
                for incident_id, source, score in top:
                    peaks.setdefault(incident_id, {})[source] = score
        return [
            IncidentFact(
                id=row.id,
                host=row.host,
                status=row.status,
                opened_at=row.opened_at,
                confirmed_at=row.confirmed_at,
                acknowledged_at=row.acknowledged_at,
                owner=row.acknowledged_by_name,
                resolved_at=row.resolved_at,
                resolution=row.resolution,
                sources=list(row.sources),
                label=label,
                observed_at=row.first_observed_at,
                last_observed_at=row.last_observed_at,
                lead_verdict_id=row.lead_verdict_id,
                peak_score=row.peak_score,
                basis=basis,
                labelled_at=labelled_at,
                peaks=peaks.get(row.id, {}),
            )
            for row, label, basis, labelled_at in rows
        ]

    def alert_host_days(self, start: datetime, end: datetime, site: str | None = None, host: str | None = None) -> int | None:
        real = JudgeResultRow.simulated.is_(False)
        day = func.date(func.timezone("UTC", JudgeResultRow.observed_at))
        counted = select(func.count(func.distinct(func.concat(JudgeResultRow.host, "|", day)))).where(
            real,
            JudgeResultRow.verdict == "confirmed",
            JudgeResultRow.observed_at >= start,
            JudgeResultRow.observed_at < end,
        )
        if host is not None:
            counted = counted.where(JudgeResultRow.host == host)
        if site is not None:
            counted = counted.where(_site_of(JudgeResultRow.host) == site)
        with get_session_factory()() as session:
            if not session.scalar(select(JudgeResultRow.id).where(real, JudgeResultRow.observed_at.is_not(None)).limit(1)):
                return None
            return session.scalar(counted)

    def flags_near(self, start: datetime, end: datetime) -> list[tuple[str, str, datetime]] | None:
        real = JudgeResultRow.simulated.is_(False)
        with get_session_factory()() as session:
            if not session.scalar(select(JudgeResultRow.id).where(real, JudgeResultRow.observed_at.is_not(None)).limit(1)):
                return None
            rows = session.execute(
                select(JudgeResultRow.host, JudgeResultRow.source_service, JudgeResultRow.observed_at).where(
                    real, JudgeResultRow.observed_at >= start, JudgeResultRow.observed_at < end
                )
            ).all()
        return [(host, source, at) for host, source, at in rows]

    def clear(self) -> None:
        with get_session_factory()() as session:
            # TRUNCATE, not DELETE: judge_policy's append-only trigger refuses
            # row deletes. CASCADE takes the feedback tables with the verdicts.
            session.execute(
                text(
                    "TRUNCATE judge_results, judge_policy, incidents, incident_events, host_snoozes, handovers, "
                    "breach_episodes CASCADE"
                )
            )
            session.commit()

    def healthy(self) -> bool:
        try:
            with get_session_factory()() as session:
                session.execute(text("SELECT 1"))
            return True
        except SQLAlchemyError as exc:
            logger.warning("Database health check failed: %s", exc)
            return False
