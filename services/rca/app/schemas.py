"""
The RCA contract.

Every RCA has this shape, whether an LLM wrote it or the template did.
The dashboard and the database never have to check which path produced it.
"""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Confidence = Literal["low", "medium", "high"]
Source = Literal["llm", "template"]
# "log" is only on RCAs stored before the mocked logs were removed; nothing makes it now.
EvidenceType = Literal["metric", "log", "peer_risk", "model"]

# Agents may only pick a cause from this list. Anything else becomes "unknown".
LikelyCause = Literal[
    "cpu_saturation",
    "memory_pressure",
    "disk_io",
    "scheduled_job",
    "application_error",
    "unknown",
]


class Alert(BaseModel):
    """A flagged host to investigate: a confirmed judge verdict, or a manual POST."""

    alert_id: str = Field(min_length=1, max_length=128)
    host: str = Field(min_length=1, max_length=253)
    detected_at: datetime
    source_service: Literal["detection", "prediction", "forecasting"]
    score: float = Field(ge=0.0, le=1.0)
    detail: str | None = Field(default=None, max_length=1000)
    # The data time of the bucket the model flagged. The metrics window ends here, so a late analysis still looks at
    # the readings behind the flag; None (older verdicts, a manual POST) falls back to the feed's newest bucket.
    observed_at: datetime | None = None


class Evidence(BaseModel):
    """One fact supporting the summary. Every sentence must point to one of these."""

    id: str = Field(min_length=1, max_length=64)
    type: EvidenceType
    reference: str  # metric name, peer rule, or model name
    observed_at: datetime
    value: str  # the metric's trend, the model's result, or the rule result
    mocked: bool = False  # true on the old generated log lines; never set now


class AgentContribution(BaseModel):
    """Which step produced which evidence. Shown in the dashboard."""

    agent: str
    evidence_ids: list[str]


class RCA(BaseModel):
    """One root-cause analysis, as stored and as served."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    alert_id: str
    host: str
    summary: str  # a headline, then one "- " line per finding
    likely_cause: LikelyCause
    evidence: list[Evidence]
    confidence: Confidence
    suggested_action: str
    peers_at_risk: list[str] = Field(default_factory=list)
    agent_contributions: list[AgentContribution] = Field(default_factory=list)
    source: Source
    created_at: datetime
    reset_at: datetime | None = None  # set when a demo reset hid it


class DemoResetRequest(BaseModel):
    alert_ids: list[str]


class ErrorDetail(BaseModel):
    code: str
    message: str
    request_id: str


class ErrorResponse(BaseModel):
    error: ErrorDetail


# ----- ratings: was the RCA right? (HLD rca-feedback §4.1, §6) ----------

RatingValue = Literal["right", "wrong"]


class RatingRequest(BaseModel):
    """What the operator gives. The actor comes from the token, never the body."""

    model_config = ConfigDict(extra="forbid")

    rating: RatingValue
    correct_cause: LikelyCause | None = None  # only with "wrong"
    note: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def _cause_only_when_wrong(self) -> "RatingRequest":
        if self.rating == "right" and self.correct_cause is not None:
            raise ValueError("correct_cause goes only with a wrong rating")
        # Blank becomes None, as the judge does with alert notes.
        self.note = (self.note or "").strip() or None
        return self


class Rating(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    rca_id: uuid.UUID
    rating: RatingValue
    correct_cause: LikelyCause | None
    note: str | None
    actor_id: str
    actor_name: str
    revision: int
    created_at: datetime
    updated_at: datetime


class RatingEnvelope(BaseModel):
    """One RCA's current rating, or None when nobody has rated it."""

    rca_id: uuid.UUID
    rating: Rating | None


class RatedRow(BaseModel):
    """One rated RCA, as the summary counts it: what it said, and what the operator said."""

    likely_cause: LikelyCause
    source: Source
    rating: RatingValue
    correct_cause: LikelyCause | None


class CauseAccuracy(BaseModel):
    cause: LikelyCause
    rated: int
    right: int
    accuracy: float


class SourceAccuracy(BaseModel):
    source: Source
    rated: int
    right: int
    accuracy: float


class Correction(BaseModel):
    said: LikelyCause
    was: LikelyCause
    count: int


class RatingSummary(BaseModel):
    total: int  # visible RCAs, rated or not
    rated: int
    right: int
    wrong: int
    accuracy: float | None  # None when nothing is rated
    by_cause: list[CauseAccuracy]
    by_source: list[SourceAccuracy]
    corrections: list[Correction]
