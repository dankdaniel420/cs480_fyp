"""An incident's activity: what people did to it, plus what the judge derives from facts it already holds."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

ActivityKind = Literal[
    "opened",
    "confirmed",
    "escalated",
    "went_quiet",
    "labelled",
    "acknowledged",
    "unacknowledged",
    "assigned",
    "commented",
    "resolved",
    "reopened",
    "snoozed",
    "unsnoozed",
]
Meta = dict[str, str | float | None]


class StoredEvent(BaseModel):
    """One row of `incident_events`: a person's action (actor_id None: the judge itself)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    incident_id: uuid.UUID
    kind: ActivityKind
    at: datetime
    actor_id: str | None = None
    actor_name: str | None = None
    note: str | None = None
    meta: Meta = {}


class ReopenRequest(BaseModel):
    """Why it is being reopened; the actor comes from the verified token."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(max_length=500)


class ActivityEntry(BaseModel):
    """One line of the incident's story. Names, notes and times only: nothing the audit log protects."""

    id: str
    kind: ActivityKind
    at: datetime
    # None: the judge itself ("Sentinel" on screen).
    actor_name: str | None = None
    note: str | None = None
    meta: Meta = {}


class CommentRequest(BaseModel):
    """A comment: 1 to 1000 characters after trimming. The actor comes from the verified token."""

    model_config = ConfigDict(extra="forbid")

    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class ResolveRequest(BaseModel):
    """Why it was closed, optionally."""

    model_config = ConfigDict(extra="forbid")

    note: str | None = Field(default=None, max_length=500)


class AssignRequest(BaseModel):
    """Who gets the incident. The gateway has checked the assignee and filled in the name; the actor is the token's."""

    model_config = ConfigDict(extra="forbid")

    assignee_id: str = Field(min_length=1, max_length=100)
    assignee_name: str = Field(min_length=1, max_length=200)
    # The reason; required when the assignee is not the actor (the route checks).
    note: str | None = Field(default=None, max_length=500)
