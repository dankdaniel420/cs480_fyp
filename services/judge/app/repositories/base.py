"""Storage contract. Everything above this line works with verdicts, not rows."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Protocol

from app.core.security import Actor
from app.domain.analytics import IncidentFact
from app.domain.episodes import Observation
from app.domain.metrics import AlertRecord
from app.domain.suggestions import LabelledVerdict
from app.schemas import (
    Episode,
    FeedbackHistoryEntry,
    FeedbackRecord,
    Incident,
    IncidentStatus,
    JudgeResult,
    Outcome,
    Policy,
    PolicyDocument,
    StoredEvent,
    VerdictState,
)
from app.schemas.handover import Handover, HandoverSummary, SnoozedHost


class PolicyConflict(Exception):
    """Someone saved a newer policy version first."""

    def __init__(self, current: Policy) -> None:
        super().__init__(f"Policy is at version {current.version}")
        self.current = current


class OpenIncidentExists(Exception):
    """The host already has an open incident of the same kind, so a resolved one cannot be reopened."""

    def __init__(self, current: Incident) -> None:
        super().__init__(f"{current.host} already has an open incident")
        self.current = current


class JudgeResultRepository(Protocol):
    def add(self, result: JudgeResult) -> JudgeResult:
        """Store a verdict as it is, outside any incident. `record` is how /submit stores one."""

    def record(self, result: JudgeResult, *, quiet: timedelta) -> JudgeResult:
        """Store a new verdict in its host's incident (domain.incidents.advance),
        atomically per host, and return it with its incident id and event. An
        acknowledged incident's acknowledgement carries over to the verdict."""

    def close_quiet_incidents(self, quiet: timedelta) -> None:
        """Resolve every open incident with no flag for `quiet`."""

    def list_incidents(
        self, limit: int, status: IncidentStatus | None = None, simulated: bool | None = None, include_reset: bool = False
    ) -> list[Incident]:
        """Most recently flagged first; `simulated` keeps only simulated (True) or real (False) ones.
        Incidents hidden by a demo reset are left out unless `include_reset`."""

    def get_incident(self, incident_id: uuid.UUID, include_reset: bool = False) -> Incident | None:
        """None when missing, or hidden by a demo reset and not `include_reset`."""

    def reset_simulated(self) -> tuple[list[uuid.UUID], int]:
        """Demo reset, in one transaction: hide (reset_at = now) every simulated verdict and incident
        not yet hidden, and resolve the open ones ('manual', by 'Demo reset'). Rows are kept, real ones
        untouched. Returns (ids of the verdicts hidden by this call, number of incidents hidden)."""

    def incident_verdicts(self, incident_id: uuid.UUID) -> list[JudgeResult]:
        """Oldest first."""

    def resolve_incident(self, incident_id: uuid.UUID, *, actor: Actor, note: str | None = None) -> Incident | None:
        """Resolve it now, by hand, with an optional note that goes on the activity row; a resolved one is
        returned as it is, and its note is not replaced. None when missing."""

    def add_comment(self, incident_id: uuid.UUID, *, actor: Actor, text: str) -> StoredEvent | None:
        """Append a comment to the incident, open or resolved. None when missing or hidden by a demo reset."""

    def list(
        self,
        limit: int,
        state: VerdictState | None = None,
        after: tuple[datetime, uuid.UUID] | None = None,
        simulated: bool | None = None,
        include_reset: bool = False,
    ) -> list[JudgeResult]:
        """Newest first, optionally only open or only acknowledged ones, or only
        simulated (True) or only real (False) ones. With
        `after` (a created_at, id keyset cursor) it is instead the verdicts
        after that point, oldest first: how a consumer reads only what's new.
        Verdicts hidden by a demo reset are left out unless `include_reset`."""

    def get(self, result_id: uuid.UUID, include_reset: bool = False) -> JudgeResult | None:
        """None when missing, or hidden by a demo reset and not `include_reset`."""

    def acknowledge(self, result_id: uuid.UUID, *, actor: Actor, note: str | None) -> JudgeResult | None:
        """Acknowledge if nobody has yet (first one wins), then return the
        verdict as it now stands: whoever's acknowledgement it carries. None
        when there is no such verdict. In an incident, every verdict of it and
        the incident itself are acknowledged together."""

    def unacknowledge(self, result_id: uuid.UUID, *, actor: Actor) -> JudgeResult | None:
        """Clear any acknowledgement, reopening the verdict and, in an incident,
        all of it. None when missing."""

    def assign_incident(
        self, incident_id: uuid.UUID, *, actor: Actor, assignee_id: str, assignee_name: str, note: str | None
    ) -> Incident | None:
        """Make the assignee the owner, replacing any acknowledgement (the incident's and all its verdicts'),
        and add an `assigned` event in the same transaction. A resolved incident is returned unchanged and
        writes nothing. None when missing."""

    def reopen_incident(self, incident_id: uuid.UUID, *, actor: Actor, reason: str) -> Incident | None:
        """Return a resolved incident to open with its owner, label and history, set `reopened_at` and add a
        `reopened` event. An open incident comes back unchanged and writes nothing. None when missing or reset.
        Raises OpenIncidentExists when the host has another open incident of the same kind."""

    def snooze_host(self, incident_id: uuid.UUID, *, hours: int, reason: str, actor: Actor) -> Incident | None:
        """Snooze the incident's host for `hours`, replacing any snooze it has, and add a `snoozed` event.
        Returns the incident with its snooze, or None when it is missing or reset."""

    def unsnooze_host(self, incident_id: uuid.UUID, *, actor: Actor) -> Incident | None:
        """End the incident's host's snooze and add an `unsnoozed` event when one was active. The incident
        comes back either way; None when it is missing or reset."""

    def active_snoozes(self) -> list[SnoozedHost]:
        """Every host's snooze that has not ended, soonest ending first."""

    def resolved_incidents(self, start: datetime, end: datetime) -> list[tuple[Incident, str | None]]:
        """Real incidents resolved in [start, end), each with its current label (None: never labelled)."""

    def last_comments(self, incident_ids: list[uuid.UUID]) -> dict[uuid.UUID, tuple[str, str | None]]:
        """The newest comment on each incident that has one, as (text, author's name)."""

    def add_handover(self, *, actor: Actor, note: str, summary: HandoverSummary) -> Handover:
        """Store the note with the summary as it is now; `since` is the summary's."""

    def list_handovers(self, limit: int) -> list[Handover]:
        """Newest first."""

    def incident_events(self, incident_id: uuid.UUID) -> list[StoredEvent]:
        """What people did to the incident, oldest first. Written in the transaction of the change itself,
        and only when it changed something: acknowledge, un-acknowledge and resolve."""

    def current_policy(self) -> Policy:
        """The newest policy. Seeds version 1 from JUDGE_CONFIRM_THRESHOLD, as
        `system`, when there is none yet."""

    def get_policy(self, version: int) -> Policy | None:
        """One version, or None when there never was one."""

    def policy_history(self, limit: int, offset: int) -> list[Policy]:
        """Newest first."""

    def save_policy(self, document: PolicyDocument, *, expected_version: int, actor: Actor, reason: str) -> Policy:
        """Append version expected_version + 1. Raises PolicyConflict when the
        current version isn't expected_version."""

    def feedback_evidence(self) -> list[LabelledVerdict]:
        """Every labelled verdict with its current label, decision input and
        revision, for the suggestion engine. Distinct verdicts only."""

    def get_feedback(self, result_id: uuid.UUID) -> FeedbackRecord | None:
        """The current label, or None when the verdict has never been labelled."""

    def upsert_feedback(
        self,
        result_id: uuid.UUID,
        *,
        label: str,
        note: str | None,
        actor: Actor,
        basis: str = "operator",
    ) -> FeedbackRecord:
        """Write or replace the current label, appending one history revision.

        An identical retry (same label, note, basis and actor) is an idempotent success
        and adds no revision. The caller has already established that the
        verdict exists.
        """

    def feedback_history(self, result_id: uuid.UUID) -> list[FeedbackHistoryEntry]:
        """Every revision, oldest first."""

    def alert_evidence(self) -> list[AlertRecord]:
        """One per confirmed incident, at the time it was confirmed, with its
        label; plus confirmed verdicts from before incidents. For the daily alert
        metrics: repeats of one incident are one alert. Inconclusive is not an alert."""

    def track_episodes(self, observations: list[Observation], *, source_id: str, horizon_h: int, flag_score: float) -> int:
        """Apply one forecast batch to the breach episodes (domain.episodes.track), atomically; returns how many
        episodes it opened or changed."""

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
        """Newest first, by the breach, or by the warning when there was none. No limit: all of them.
        `start`/`end` keep those whose breach (or warning) lies in [start, end); `site` is the host name's second label."""

    def get_episode(self, episode_id: uuid.UUID) -> Episode | None:
        """One episode with its warning_forecast (the list leaves it out), or None."""

    def forecast_verdicts(self, keys: list[tuple[str, str]]) -> dict[tuple[str, str], tuple[uuid.UUID, uuid.UUID | None]]:
        """For (host, source_id) pairs: the forecasting verdict raised for that host by that batch, as
        (verdict id, its incident id). Pairs with no such verdict are left out."""

    def incident_facts(self, start: datetime, end: datetime) -> list[IncidentFact]:
        """Real (not simulated) incidents placed in [start, end) by confirmed_at, or opened_at when
        never confirmed, each with its current label and the highest score each source gave it (`peaks`).
        For the management analytics."""

    def alert_host_days(self, start: datetime, end: datetime, site: str | None = None, host: str | None = None) -> int | None:
        """Distinct (host, UTC day of observed_at) over real confirmed verdicts observed in [start, end): the fixed-line
        comparison. Null when no real verdict carries an observed_at (a model service not yet updated)."""

    def flags_near(self, start: datetime, end: datetime) -> list[tuple[str, str, datetime]] | None:
        """(host, source service, observed_at) of every real verdict observed in [start, end), confirmed or not: the
        scorecard's "flagged a breach". Null when no real verdict carries an observed_at."""

    def clear(self) -> None:
        """Drop everything. Used by tests and local resets."""

    def healthy(self) -> bool:
        """Whether the backing store can currently be reached."""
