"""Request and response models — the service's public contract."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

Verdict = Literal["confirmed", "inconclusive"]
SourceService = Literal["detection", "prediction", "forecasting"]
# open until a person acknowledges it; un-acknowledging reopens it.
VerdictState = Literal["open", "acknowledged"]
# What a verdict did to its host's incident: opened it, made it worth telling
# people again, or only counted towards it.
IncidentEvent = Literal["opened", "escalated", "repeat"]
IncidentStatus = Literal["open", "resolved"]


class SubmitRequest(BaseModel):
    """What detection, prediction and forecasting POST for a flagged host."""

    host: str = Field(min_length=1, max_length=253)
    source_service: SourceService
    source_id: str = Field(min_length=1, max_length=128)
    score: float = Field(ge=0.0, le=1.0)
    detail: str | None = Field(default=None, max_length=1000)
    # Data time of the bucket the model flagged. The replay runs months behind the
    # wall clock, so created_at can't say which readings a flag was about.
    observed_at: AwareDatetime | None = None


class Acknowledgement(BaseModel):
    """A person has seen the verdict and owns it. Not a resolution, not a label."""

    by: str
    by_name: str
    at: datetime
    note: str | None = None


class AcknowledgeRequest(BaseModel):
    """An optional note, nothing else: the actor comes from the verified token."""

    model_config = ConfigDict(extra="forbid")

    note: str | None = Field(default=None, max_length=500)


class JudgeResult(BaseModel):
    """A verdict on one flagged host, as stored and as served."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    host: str
    verdict: Verdict
    reason: str
    confidence: float
    # The decision input the judge used. Older verdicts have no score stored.
    score: float | None = None
    source_service: SourceService
    source_id: str
    created_at: datetime
    # The policy version it was judged under; None for verdicts that predate policies.
    policy_version: int | None = None
    acknowledgement: Acknowledgement | None = None
    # None on verdicts from before incidents (migration 0007).
    incident_id: uuid.UUID | None = None
    incident_event: IncidentEvent | None = None
    # Set by the judge from source_id (demo injector batches), never by the client.
    simulated: bool = False
    # Set when a demo reset hid it; None for everything shown by default.
    reset_at: datetime | None = None
    # Data time of the flagged bucket; None on verdicts from before migration 0010.
    observed_at: datetime | None = None
    # Stored while its host was snoozed, so nobody is notified. Its incident_event stays what it really did.
    muted: bool = False


class Snooze(BaseModel):
    """A host's active snooze: until when, why, and by whom."""

    model_config = ConfigDict(from_attributes=True)

    until: datetime
    reason: str
    by_name: str
    created_at: datetime


class SnoozeRequest(BaseModel):
    """How long and why; the actor comes from the verified token."""

    model_config = ConfigDict(extra="forbid")

    hours: Literal[1, 4, 24]
    reason: str = Field(max_length=500)


class Incident(BaseModel):
    """
    One host's run of flags, from the first to the last before it went quiet or
    someone resolved it. Ownership is the incident's: acknowledging any of its
    verdicts acknowledges all of them, and the ones still to come.
    """

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    host: str
    status: IncidentStatus
    # Confirmed once any of its verdicts was.
    severity: Verdict
    opened_at: datetime
    last_flag_at: datetime
    confirmed_at: datetime | None = None
    flag_count: int
    peak_score: float
    # The score people were last notified about; a flag well above it escalates.
    notified_score: float
    sources: list[SourceService]
    # The newest verdict that opened or escalated it: the one RCA investigated.
    lead_verdict_id: uuid.UUID
    acknowledgement: Acknowledgement | None = None
    resolved_at: datetime | None = None
    # "quiet": no flags for the quiet period; "manual": a person resolved it.
    resolution: Literal["quiet", "manual"] | None = None
    resolved_by_name: str | None = None
    # A simulated incident only ever groups simulated flags, and a real one real flags.
    simulated: bool = False
    reset_at: datetime | None = None
    # The earliest and latest data time among its flags; None when none carried one.
    first_observed_at: datetime | None = None
    last_observed_at: datetime | None = None
    reopened_at: datetime | None = None
    # The host's active snooze, filled on read; None when it is not snoozed.
    snooze: Snooze | None = None


class Evidence(BaseModel):
    """A breach the readings show on the incident's host, overlapping its flags (HLD learning-loop 4.2)."""

    kind: Literal["breach_followed"] = "breach_followed"
    episode_id: uuid.UUID
    metric: str
    breach_at: datetime


class IncidentDetail(BaseModel):
    incident: Incident
    # Oldest first: how it unfolded.
    verdicts: list[JudgeResult]
    # A sustained breach on its host that its flags overlap: a fact the readings show, never a label.
    evidence: Evidence | None = None


class ErrorDetail(BaseModel):
    code: str
    message: str
    request_id: str


class ErrorResponse(BaseModel):
    """Documented so the OpenAPI schema shows what a failure looks like."""

    error: ErrorDetail
