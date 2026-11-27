"""The shift handover: what happened since the last one, and the note that goes with it. All times are alert time."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.schemas.analytics import ResponseTotals
from app.schemas.feedback import FeedbackLabel
from app.schemas.judge import Snooze, Verdict


class OpenRow(BaseModel):
    incident_id: uuid.UUID
    host: str
    severity: Verdict
    opened_at: datetime
    owner_name: str | None
    snooze: Snooze | None
    last_comment: str | None
    last_comment_by: str | None


class ResolvedRow(BaseModel):
    incident_id: uuid.UUID
    host: str
    severity: Verdict
    resolved_at: datetime
    resolution: Literal["quiet", "manual"]
    resolved_by_name: str | None
    # None: not labelled yet. Never inferred from a breach that followed.
    label: FeedbackLabel | None


class SnoozedHost(Snooze):
    host: str


class HandoverSummary(BaseModel):
    since: datetime
    until: datetime
    totals: ResponseTotals
    open: list[OpenRow]
    resolved: list[ResolvedRow]
    snoozed: list[SnoozedHost]


class Handover(BaseModel):
    id: uuid.UUID
    created_at: datetime
    by_id: str
    by_name: str
    since: datetime
    note: str
    summary: HandoverSummary


class HandoverRequest(BaseModel):
    """The note for the next shift: 1 to 2000 characters after trimming. The author comes from the verified token."""

    model_config = ConfigDict(extra="forbid")

    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
