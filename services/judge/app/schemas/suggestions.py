"""SCRUM-194 response shapes: read-only per-host threshold suggestions."""

from datetime import datetime

from pydantic import BaseModel


class HostSuggestionOut(BaseModel):
    """The public shape mirrors the domain outcome exactly."""

    host: str
    current_threshold: float
    suggested_threshold: float | None
    labels_used: int
    real_incident_labels: int
    false_alarm_labels: int
    labelled_alerts_before: int
    labelled_alerts_after: int
    expected_alert_count_change: int
    diagnostic: str | None = None


class PolicySuggestions(BaseModel):
    """GET /policy/suggestions. Read-only: suggestions never change the policy."""

    # No versioned policy store yet (SCRUM-174); explicit unknown, not fabricated.
    policy_version: int | None = None
    computed_at: datetime
    evidence_from: datetime | None = None
    evidence_to: datetime | None = None
    feedback_revision_fingerprint: str | None = None
    suggestions: list[HostSuggestionOut] = []
