"""Response shapes for the label queue, counter and export, the score histogram and the policy impact (HLD learning-loop 6)."""

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.feedback import FeedbackBasis, FeedbackLabel
from app.schemas.judge import Evidence, SourceService


class QueueRow(BaseModel):
    incident_id: uuid.UUID
    # The verdict to label through (POST /verdicts/{id}/feedback).
    lead_verdict_id: uuid.UUID
    host: str
    sources: list[SourceService]
    confirmed_at: datetime
    resolved_at: datetime
    peak_score: float
    evidence: Evidence | None


class LabelQueue(BaseModel):
    # Every incident waiting for a label, whatever `limit` cut the rows to.
    waiting: int
    rows: list[QueueRow]


class HostLabels(BaseModel):
    host: str
    labels: int
    # Labels the suggestion engine wants on a host before it suggests a line.
    needed: int


class LabelSummary(BaseModel):
    since: datetime | None
    labelled: int
    real: int
    false_alarm: int
    # Labels made by confirming a suggestion rather than on the operator's own call.
    suggested: int
    waiting: int
    host: HostLabels | None


class LabelExportRow(BaseModel):
    """One labelled incident. No actor and no note: who said it stays in the judge."""

    incident_id: uuid.UUID
    host: str
    sources: list[SourceService]
    label: FeedbackLabel
    basis: FeedbackBasis
    labelled_at: datetime
    first_observed_at: datetime | None
    last_observed_at: datetime | None
    peak_score: float


class ScoreBin(BaseModel):
    """Incidents whose peak score is in [bin/100, (bin+1)/100), by truth class. Empty bins are left out."""

    bin: int
    real: int
    false_alarm: int
    breach_followed: int
    unknown: int


class ScoreHistogram(BaseModel):
    clock: Literal["alert"] = "alert"
    from_date: date
    to_date: date
    source: str | None
    host: str | None
    policy_version: int
    # The line that applies: the host's own with `host=`, else the global one.
    current: float
    # Incidents in the bins. Incidents with no stored score (from before the column) are in `unscored`, not here.
    incidents: int
    unscored: int
    # Without `host=`, hosts that have their own line are left out, because the global line does not move them.
    excluded_hosts: int
    bins: list[ScoreBin]


class PolicyLine(BaseModel):
    version: int
    confirm_threshold: float


class ImpactCounts(BaseModel):
    """Of the confirmed incidents: how many carry each truth class. Unknown is what is left."""

    confirmed: int
    real: int
    false_alarm: int
    breach_followed: int


class Judged(BaseModel):
    before: ImpactCounts
    after: ImpactCounts


class PolicyImpact(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    version: int
    changed_at: datetime
    # How long each side looks: 7 days, or as long as the earlier version was in force.
    window_hours: int
    # False while the window after the change is still running; `followed_hours` is how much of it has.
    complete: bool
    followed_hours: int
    from_: PolicyLine | None = Field(default=None, alias="from")
    to: PolicyLine
    # Incidents before the change with no stored score, which cannot be judged again.
    unscored: int
    same_alerts: Judged | None
    what_followed: Judged | None
