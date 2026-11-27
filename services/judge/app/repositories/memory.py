from __future__ import annotations

import threading
import uuid
from datetime import datetime, timedelta, timezone

from app.config import settings
from app.core.security import Actor
from app.domain.analytics import IncidentFact, event_time, site_of
from app.domain.episodes import Observation, track
from app.domain.feedback import is_same_revision
from app.domain.incidents import advance, close_quietly, is_quiet
from app.domain.metrics import AlertRecord
from app.domain.snooze import breaks_through, is_active
from app.domain.suggestions import LabelledVerdict, ScoredVerdict, labelled_incidents
from app.repositories.base import OpenIncidentExists, PolicyConflict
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


def seed_policy() -> Policy:
    return Policy(
        version=1,
        policy=PolicyDocument(confirm_threshold=settings.confirm_threshold),
        changed_by=None,
        changed_by_name="system",
        reason="Seeded from JUDGE_CONFIRM_THRESHOLD",
        created_at=datetime.now(timezone.utc),
    )


def in_state(result: JudgeResult, state: VerdictState | None) -> bool:
    return state is None or (result.acknowledgement is None) == (state == "open")


class InMemoryJudgeResultRepository:
    """Verdicts, their feedback and the policy for a single process: tests, and
    a bare `uvicorn` run."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._results: list[JudgeResult] = []
        self._feedback: dict[uuid.UUID, FeedbackRecord] = {}
        self._history: dict[uuid.UUID, list[FeedbackHistoryEntry]] = {}
        self._policies: list[Policy] = []
        self._incidents: dict[uuid.UUID, Incident] = {}
        self._episodes: dict[uuid.UUID, Episode] = {}
        self._events: list[StoredEvent] = []
        self._snoozes: dict[str, Snooze] = {}
        # Hosts whose snooze was set on a simulated incident: a demo reset removes them.
        self._simulated_snoozes: set[str] = set()
        self._handovers: list[Handover] = []

    def add(self, result: JudgeResult) -> JudgeResult:
        with self._lock:
            self._results.append(result)
        return result

    def _with_snooze(self, incident: Incident) -> Incident:
        """The incident with its host's active snooze, as it is read."""
        snooze = self._snoozes.get(incident.host)
        return incident.model_copy(update={"snooze": snooze if is_active(snooze, datetime.now(timezone.utc)) else None})

    def _close_quiet(self, quiet: timedelta) -> None:
        now = datetime.now(timezone.utc)
        for incident_id, incident in list(self._incidents.items()):
            if is_quiet(incident, now, quiet):
                self._incidents[incident_id] = close_quietly(incident, quiet)

    def record(self, result: JudgeResult, *, quiet: timedelta) -> JudgeResult:
        with self._lock:
            self._close_quiet(quiet)
            current = next(
                (
                    i
                    for i in self._incidents.values()
                    if i.host == result.host and i.simulated == result.simulated and i.status == "open"
                ),
                None,
            )
            incident, event = advance(current, result)
            self._incidents[incident.id] = incident
            muted = False
            if is_active(self._snoozes.get(result.host), datetime.now(timezone.utc)):
                if breaks_through(result, event, current.severity if current else None):
                    # A real problem ends the snooze and notifies as usual.
                    del self._snoozes[result.host]
                    self._simulated_snoozes.discard(result.host)
                    self._add_event(
                        incident.id, "unsnoozed", None, datetime.now(timezone.utc), meta={"cause": "confirmed_alert"}
                    )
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
            self._results.append(stored)
            return stored

    def close_quiet_incidents(self, quiet: timedelta) -> None:
        with self._lock:
            self._close_quiet(quiet)

    def list_incidents(
        self, limit: int, status: IncidentStatus | None = None, simulated: bool | None = None, include_reset: bool = False
    ) -> list[Incident]:
        with self._lock:
            chosen = [
                i
                for i in self._incidents.values()
                if (status is None or i.status == status)
                and (simulated is None or i.simulated == simulated)
                and (include_reset or i.reset_at is None)
            ]
        return [self._with_snooze(i) for i in sorted(chosen, key=lambda i: i.last_flag_at, reverse=True)[:limit]]

    def get_incident(self, incident_id: uuid.UUID, include_reset: bool = False) -> Incident | None:
        with self._lock:
            incident = self._incidents.get(incident_id)
            return self._with_snooze(incident) if incident and (include_reset or incident.reset_at is None) else None

    def reset_simulated(self) -> tuple[list[uuid.UUID], int]:
        now = datetime.now(timezone.utc)
        with self._lock:
            for host in self._simulated_snoozes:
                self._snoozes.pop(host, None)
            self._simulated_snoozes.clear()
            hidden = 0
            for incident_id, incident in list(self._incidents.items()):
                if not incident.simulated or incident.reset_at is not None:
                    continue
                update: dict = {"reset_at": now}
                if incident.status == "open":
                    update |= {
                        "status": "resolved",
                        "resolution": "manual",
                        "resolved_at": now,
                        "resolved_by_name": "Demo reset",
                    }
                self._incidents[incident_id] = incident.model_copy(update=update)
                hidden += 1
            ids: list[uuid.UUID] = []
            for index, result in enumerate(self._results):
                if result.simulated and result.reset_at is None:
                    self._results[index] = result.model_copy(update={"reset_at": now})
                    ids.append(result.id)
            return ids, hidden

    def incident_verdicts(self, incident_id: uuid.UUID) -> list[JudgeResult]:
        with self._lock:
            return [r for r in self._results if r.incident_id == incident_id]

    def resolve_incident(self, incident_id: uuid.UUID, *, actor: Actor, note: str | None = None) -> Incident | None:
        with self._lock:
            incident = self._incidents.get(incident_id)
            if incident is None or incident.reset_at is not None:
                return None
            if incident.status == "resolved":
                return incident
            resolved = incident.model_copy(
                update={
                    "status": "resolved",
                    "resolution": "manual",
                    "resolved_at": datetime.now(timezone.utc),
                    "resolved_by_name": actor.name,
                }
            )
            self._incidents[incident_id] = resolved
            self._add_event(incident_id, "resolved", actor, resolved.resolved_at, note)
            return resolved

    def add_comment(self, incident_id: uuid.UUID, *, actor: Actor, text: str) -> StoredEvent | None:
        with self._lock:
            incident = self._incidents.get(incident_id)
            if incident is None or incident.reset_at is not None:
                return None
            self._add_event(incident_id, "commented", actor, datetime.now(timezone.utc), text)
            return self._events[-1]

    def snooze_host(self, incident_id: uuid.UUID, *, hours: int, reason: str, actor: Actor) -> Incident | None:
        with self._lock:
            incident = self._incidents.get(incident_id)
            if incident is None or incident.reset_at is not None:
                return None
            now = datetime.now(timezone.utc)
            until = now + timedelta(hours=hours)
            self._snoozes[incident.host] = Snooze(until=until, reason=reason, by_name=actor.name, created_at=now)
            (self._simulated_snoozes.add if incident.simulated else self._simulated_snoozes.discard)(incident.host)
            self._add_event(incident_id, "snoozed", actor, now, reason, {"until": until.isoformat()})
            return self._with_snooze(incident)

    def unsnooze_host(self, incident_id: uuid.UUID, *, actor: Actor) -> Incident | None:
        with self._lock:
            incident = self._incidents.get(incident_id)
            if incident is None or incident.reset_at is not None:
                return None
            ended = self._snoozes.pop(incident.host, None)
            self._simulated_snoozes.discard(incident.host)
            if is_active(ended, datetime.now(timezone.utc)):
                self._add_event(incident_id, "unsnoozed", actor, datetime.now(timezone.utc), meta={"cause": "manual"})
            return self._with_snooze(incident)

    def reopen_incident(self, incident_id: uuid.UUID, *, actor: Actor, reason: str) -> Incident | None:
        with self._lock:
            incident = self._incidents.get(incident_id)
            if incident is None or incident.reset_at is not None:
                return None
            if incident.status == "open":
                return incident
            other = next(
                (
                    i
                    for i in self._incidents.values()
                    if i.host == incident.host and i.simulated == incident.simulated and i.status == "open"
                ),
                None,
            )
            if other is not None:
                raise OpenIncidentExists(other)
            now = datetime.now(timezone.utc)
            reopened = incident.model_copy(
                update={"status": "open", "resolved_at": None, "resolution": None, "resolved_by_name": None, "reopened_at": now}
            )
            self._incidents[incident_id] = reopened
            self._add_event(incident_id, "reopened", actor, now, reason)
            return reopened

    def list(
        self,
        limit: int,
        state: VerdictState | None = None,
        after: tuple[datetime, uuid.UUID] | None = None,
        simulated: bool | None = None,
        include_reset: bool = False,
    ) -> list[JudgeResult]:
        with self._lock:
            results = [
                r
                for r in self._results
                if in_state(r, state)
                and (simulated is None or r.simulated == simulated)
                and (include_reset or r.reset_at is None)
            ]
        if after is not None:
            return sorted((r for r in results if (r.created_at, r.id) > after), key=lambda r: (r.created_at, r.id))[:limit]
        return list(reversed(results))[:limit]

    def get(self, result_id: uuid.UUID, include_reset: bool = False) -> JudgeResult | None:
        with self._lock:
            result = next((r for r in self._results if r.id == result_id), None)
            return result if result and (include_reset or result.reset_at is None) else None

    def _add_event(
        self,
        incident_id: uuid.UUID,
        kind: str,
        actor: Actor | None,
        at: datetime,
        note: str | None = None,
        meta: dict | None = None,
    ) -> None:
        self._events.append(
            StoredEvent(
                id=uuid.uuid4(),
                incident_id=incident_id,
                kind=kind,
                at=at,
                actor_id=actor.id if actor else None,
                actor_name=actor.name if actor else None,
                note=note,
                meta=meta or {},
            )
        )

    def _set_acknowledgement(self, result_id: uuid.UUID, decide, actor: Actor) -> JudgeResult | None:
        """Set the verdict's acknowledgement to `decide(current)`, and its whole
        incident's with it, under the lock. None when the verdict is missing."""
        with self._lock:
            target = next((r for r in self._results if r.id == result_id), None)
            if target is None or target.reset_at is not None:
                return None
            before = target.acknowledgement
            acknowledgement = decide(before)
            if target.incident_id in self._incidents:
                if before is None and acknowledgement is not None:
                    self._add_event(target.incident_id, "acknowledged", actor, acknowledgement.at, acknowledgement.note)
                elif before is not None and acknowledgement is None:
                    self._add_event(target.incident_id, "unacknowledged", actor, datetime.now(timezone.utc))
            for index, result in enumerate(self._results):
                if result.id == result_id or (target.incident_id and result.incident_id == target.incident_id):
                    self._results[index] = result.model_copy(update={"acknowledgement": acknowledgement})
            if target.incident_id in self._incidents:
                incident = self._incidents[target.incident_id]
                self._incidents[target.incident_id] = incident.model_copy(update={"acknowledgement": acknowledgement})
            return next(r for r in self._results if r.id == result_id)

    def acknowledge(self, result_id: uuid.UUID, *, actor: Actor, note: str | None) -> JudgeResult | None:
        acknowledgement = Acknowledgement(by=actor.id, by_name=actor.name, at=datetime.now(timezone.utc), note=note)
        # First one wins: an existing acknowledgement stays.
        return self._set_acknowledgement(result_id, lambda current: current or acknowledgement, actor)

    def unacknowledge(self, result_id: uuid.UUID, *, actor: Actor) -> JudgeResult | None:
        return self._set_acknowledgement(result_id, lambda _: None, actor)

    def assign_incident(
        self, incident_id: uuid.UUID, *, actor: Actor, assignee_id: str, assignee_name: str, note: str | None
    ) -> Incident | None:
        with self._lock:
            incident = self._incidents.get(incident_id)
            if incident is None or incident.reset_at is not None:
                return None
            if incident.status == "resolved":
                return incident
            owner = Acknowledgement(by=assignee_id, by_name=assignee_name, at=datetime.now(timezone.utc), note=note)
            for index, result in enumerate(self._results):
                if result.incident_id == incident_id:
                    self._results[index] = result.model_copy(update={"acknowledgement": owner})
            assigned = incident.model_copy(update={"acknowledgement": owner})
            self._incidents[incident_id] = assigned
            before = incident.acknowledgement
            meta = {"assignee_id": assignee_id, "assignee_name": assignee_name, "from_name": before.by_name if before else None}
            self._add_event(incident_id, "assigned", actor, owner.at, note, meta)
            return assigned

    def active_snoozes(self) -> list[SnoozedHost]:
        now = datetime.now(timezone.utc)
        with self._lock:
            active = [SnoozedHost(host=h, **s.model_dump()) for h, s in self._snoozes.items() if is_active(s, now)]
        return sorted(active, key=lambda s: s.until)

    def resolved_incidents(self, start: datetime, end: datetime) -> list[tuple[Incident, str | None]]:
        with self._lock:
            chosen = [
                i
                for i in self._incidents.values()
                if i.status == "resolved" and not i.simulated and i.resolved_at is not None and start <= i.resolved_at < end
            ]
            out = []
            for incident in chosen:
                labels = [
                    self._feedback[r.id] for r in self._results if r.incident_id == incident.id and r.id in self._feedback
                ]
                out.append((incident, max(labels, key=lambda f: f.updated_at).label if labels else None))
            return out

    def last_comments(self, incident_ids: list[uuid.UUID]) -> dict[uuid.UUID, tuple[str, str | None]]:
        with self._lock:
            newest = {e.incident_id: (e.note, e.actor_name) for e in self._events if e.kind == "commented"}
        return {i: newest[i] for i in incident_ids if i in newest}

    def add_handover(self, *, actor: Actor, note: str, summary: HandoverSummary) -> Handover:
        handover = Handover(
            id=uuid.uuid4(),
            created_at=datetime.now(timezone.utc),
            by_id=actor.id,
            by_name=actor.name,
            since=summary.since,
            note=note,
            summary=summary,
        )
        with self._lock:
            self._handovers.append(handover)
        return handover

    def list_handovers(self, limit: int) -> list[Handover]:
        with self._lock:
            return sorted(self._handovers, key=lambda h: h.created_at, reverse=True)[:limit]

    def incident_events(self, incident_id: uuid.UUID) -> list[StoredEvent]:
        with self._lock:
            return sorted((e for e in self._events if e.incident_id == incident_id), key=lambda e: e.at)

    def current_policy(self) -> Policy:
        with self._lock:
            if not self._policies:
                self._policies.append(seed_policy())
            return self._policies[-1]

    def get_policy(self, version: int) -> Policy | None:
        history = self.policy_history(10**6, 0)
        return next((p for p in history if p.version == version), None)

    def policy_history(self, limit: int, offset: int) -> list[Policy]:
        self.current_policy()
        with self._lock:
            return list(reversed(self._policies))[offset : offset + limit]

    def save_policy(self, document: PolicyDocument, *, expected_version: int, actor: Actor, reason: str) -> Policy:
        current = self.current_policy()
        with self._lock:
            if self._policies[-1].version != expected_version:
                raise PolicyConflict(self._policies[-1])
            saved = Policy(
                version=current.version + 1,
                policy=document,
                changed_by=actor.id,
                changed_by_name=actor.name,
                reason=reason,
                created_at=datetime.now(timezone.utc),
            )
            self._policies.append(saved)
            return saved

    def get_feedback(self, result_id: uuid.UUID) -> FeedbackRecord | None:
        with self._lock:
            return self._feedback.get(result_id)

    def upsert_feedback(
        self,
        result_id: uuid.UUID,
        *,
        label: str,
        note: str | None,
        actor: Actor,
        basis: str = "operator",
    ) -> FeedbackRecord:
        # One lock for the whole read-decide-write, so two concurrent relabels
        # serialise the same way the Postgres transaction does.
        with self._lock:
            current = self._feedback.get(result_id)
            if is_same_revision(current, label=label, note=note, actor_id=actor.id, basis=basis):
                return current
            now = datetime.now(timezone.utc)
            revision = (current.revision + 1) if current else 1
            record = FeedbackRecord(
                verdict_id=result_id,
                label=label,
                note=note,
                basis=basis,
                actor_id=actor.id,
                actor_name=actor.name,
                revision=revision,
                created_at=current.created_at if current else now,
                updated_at=now,
            )
            self._feedback[result_id] = record
            self._history.setdefault(result_id, []).append(
                FeedbackHistoryEntry(
                    revision=revision,
                    label=label,
                    note=note,
                    basis=basis,
                    actor_id=actor.id,
                    actor_name=actor.name,
                    created_at=now,
                )
            )
            return record

    def feedback_history(self, result_id: uuid.UUID) -> list[FeedbackHistoryEntry]:
        with self._lock:
            return list(self._history.get(result_id, []))

    def feedback_evidence(self) -> list[LabelledVerdict]:
        """Every labelled real incident with its current label and decision input (demo injections never tune thresholds)."""
        with self._lock:
            verdicts: list[ScoredVerdict] = []
            for result in self._results:
                if result.simulated:
                    continue
                feedback = self._feedback.get(result.id)
                verdicts.append(
                    ScoredVerdict(
                        verdict_id=result.id,
                        incident_id=result.incident_id,
                        host=result.host,
                        score=result.score,
                        label=feedback.label if feedback else None,
                        revision=feedback.revision if feedback else None,
                        labelled_at=feedback.updated_at if feedback else None,
                        basis=feedback.basis if feedback else None,
                    )
                )
            return labelled_incidents(verdicts)

    def alert_evidence(self) -> list[AlertRecord]:
        """One per confirmed real incident, plus confirmed verdicts from before incidents."""
        with self._lock:
            records: list[AlertRecord] = []
            for incident in self._incidents.values():
                if incident.confirmed_at is None or incident.simulated:
                    continue
                labels = [
                    self._feedback[r.id] for r in self._results if r.incident_id == incident.id and r.id in self._feedback
                ]
                label = max(labels, key=lambda f: f.updated_at).label if labels else None
                records.append(AlertRecord(host=incident.host, created_at=incident.confirmed_at, label=label))
            for result in self._results:
                if result.verdict != "confirmed" or result.incident_id is not None:
                    continue
                feedback = self._feedback.get(result.id)
                records.append(
                    AlertRecord(host=result.host, created_at=result.created_at, label=feedback.label if feedback else None)
                )
            return records

    def track_episodes(self, observations: list[Observation], *, source_id: str, horizon_h: int, flag_score: float) -> int:
        now = datetime.now(timezone.utc)
        with self._lock:
            changed: list[Episode] = []
            for obs in observations:
                own = [e for e in self._episodes.values() if (e.host, e.metric) == (obs.host, obs.metric)]
                changed += track(own, obs, source_id=source_id, horizon_h=horizon_h, flag_score=flag_score, now=now)
            self._episodes.update({e.id: e for e in changed})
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
        with self._lock:
            chosen = [
                e
                for e in self._episodes.values()
                if (host is None or e.host == host)
                and (metric is None or e.metric == metric)
                and (outcome is None or e.outcome == outcome)
                and (site is None or site_of(e.host) == site)
                and (start is None or start <= event_time(e))
                and (end is None or event_time(e) < end)
            ]
        return sorted(chosen, key=lambda e: e.breach_at or e.predicted_at, reverse=True)[:limit]

    def get_episode(self, episode_id: uuid.UUID) -> Episode | None:
        with self._lock:
            return self._episodes.get(episode_id)

    def forecast_verdicts(self, keys: list[tuple[str, str]]) -> dict[tuple[str, str], tuple[uuid.UUID, uuid.UUID | None]]:
        wanted = set(keys)
        found: dict[tuple[str, str], tuple[uuid.UUID, uuid.UUID | None]] = {}
        with self._lock:
            for r in self._results:  # oldest first: the first one a batch raised for a host
                key = (r.host, r.source_id)
                if r.source_service == "forecasting" and r.reset_at is None and key in wanted:
                    found.setdefault(key, (r.id, r.incident_id))
        return found

    def _peaks(self, incident_id: uuid.UUID) -> dict[str, float]:
        peaks: dict[str, float] = {}
        for r in self._results:
            if r.incident_id == incident_id and r.score is not None:
                peaks[r.source_service] = max(peaks.get(r.source_service, r.score), r.score)
        return peaks

    def incident_facts(self, start: datetime, end: datetime) -> list[IncidentFact]:
        with self._lock:
            facts = []
            for incident in self._incidents.values():
                placed = incident.confirmed_at or incident.opened_at
                if incident.simulated or not start <= placed < end:
                    continue
                labels = [
                    self._feedback[r.id] for r in self._results if r.incident_id == incident.id and r.id in self._feedback
                ]
                ack = incident.acknowledgement
                newest = max(labels, key=lambda f: f.updated_at) if labels else None
                facts.append(
                    IncidentFact(
                        id=incident.id,
                        host=incident.host,
                        status=incident.status,
                        opened_at=incident.opened_at,
                        confirmed_at=incident.confirmed_at,
                        acknowledged_at=ack.at if ack else None,
                        owner=ack.by_name if ack else None,
                        resolved_at=incident.resolved_at,
                        resolution=incident.resolution,
                        sources=list(incident.sources),
                        label=newest.label if newest else None,
                        observed_at=incident.first_observed_at,
                        last_observed_at=incident.last_observed_at,
                        lead_verdict_id=incident.lead_verdict_id,
                        peak_score=incident.peak_score,
                        basis=newest.basis if newest else None,
                        labelled_at=newest.updated_at if newest else None,
                        peaks=self._peaks(incident.id),
                    )
                )
            return facts

    def alert_host_days(self, start: datetime, end: datetime, site: str | None = None, host: str | None = None) -> int | None:
        with self._lock:
            seen = [r for r in self._results if not r.simulated and r.observed_at is not None]
        if not seen:
            return None
        return len(
            {
                (r.host, r.observed_at.astimezone(timezone.utc).date())
                for r in seen
                if r.verdict == "confirmed"
                and start <= r.observed_at < end
                and (site is None or site_of(r.host) == site)
                and (host is None or r.host == host)
            }
        )

    def flags_near(self, start: datetime, end: datetime) -> list[tuple[str, str, datetime]] | None:
        with self._lock:
            seen = [r for r in self._results if not r.simulated and r.observed_at is not None]
        if not seen:
            return None
        return [(r.host, r.source_service, r.observed_at) for r in seen if start <= r.observed_at < end]

    def clear(self) -> None:
        with self._lock:
            self._results.clear()
            self._feedback.clear()
            self._history.clear()
            self._policies.clear()
            self._incidents.clear()
            self._episodes.clear()
            self._events.clear()
            self._snoozes.clear()
            self._simulated_snoozes.clear()
            self._handovers.clear()

    def healthy(self) -> bool:
        return True
