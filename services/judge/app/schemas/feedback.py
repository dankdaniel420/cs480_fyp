"""
Operator feedback on a verdict: whether an alert was a real incident or a
false alarm, who decided it and when.

One current label is kept per verdict; every change is retained separately in
the history. Actor identity is never taken from the request body — it comes
from the verified actor the permission dependency resolves (see
`app/core/security.py` and `app/api/deps.py`).
"""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

FeedbackLabel = Literal["real_incident", "false_alarm"]
# `suggested`: the operator clicked the pre-filled "Confirm real incident" on an incident a breach followed.
FeedbackBasis = Literal["operator", "suggested"]

# The contract limit for a note, enforced by the API and mirrored in the UI.
MAX_NOTE_LENGTH = 500


class FeedbackRequest(BaseModel):
    """What an operator submits: a label and an optional note, nothing else.

    `extra="forbid"` so a forged `actor_id`/`actor_name` is a 422 rather than a
    silently ignored field.
    """

    model_config = ConfigDict(extra="forbid")

    label: FeedbackLabel
    note: str | None = Field(default=None, max_length=MAX_NOTE_LENGTH)
    basis: FeedbackBasis = "operator"


class FeedbackRecord(BaseModel):
    """The current label on one verdict, as stored and as served."""

    model_config = ConfigDict(from_attributes=True)

    verdict_id: uuid.UUID
    label: FeedbackLabel
    note: str | None
    basis: FeedbackBasis = "operator"
    actor_id: str
    actor_name: str
    # 1 for the first label; increments on every change. Equal to the newest
    # history entry's revision.
    revision: int
    # When this verdict was first labelled.
    created_at: datetime
    # When the current revision was set. Drives "who/when" in the UI.
    updated_at: datetime


class FeedbackHistoryEntry(BaseModel):
    """One immutable revision, newest last. The audit record of a label change."""

    model_config = ConfigDict(from_attributes=True)

    revision: int
    label: FeedbackLabel
    note: str | None
    basis: FeedbackBasis = "operator"
    actor_id: str
    actor_name: str
    created_at: datetime


class VerdictFeedback(BaseModel):
    """GET response. An existing verdict with no feedback is a 200 with
    `feedback=None`; only a missing verdict is a 404."""

    verdict_id: uuid.UUID
    feedback: FeedbackRecord | None
