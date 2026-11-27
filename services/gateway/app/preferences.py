"""
A user's preferences: theme, timezone and which notifications they get.

Stored per user once they first save; until then the role's defaults apply.
Roles limit only which notification events a user may pick, because a user
may hear only about what they could see, and that limit is re-checked on
every save and again by the notifier on every send.
"""

import re
import zoneinfo
from functools import cache
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models import User, UserPreferences
from app.permissions import permissions_for

Theme = Literal["light", "dark", "system"]

# Each event, and the permission a user needs to subscribe to it.
EVENT_PERMISSIONS = {
    "alert.confirmed": "monitoring:read",
    "alert.inconclusive": "monitoring:read",
    "alert.acknowledged": "monitoring:read",
    "threshold.changed": "thresholds:write",
}

_HH_MM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class QuietHours(BaseModel):
    """In the user's zone; start and end may cross midnight. Email only (deferred)."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    start: str = "22:00"
    end: str = "07:00"

    @field_validator("start", "end")
    @classmethod
    def _hh_mm(cls, value: str) -> str:
        if not _HH_MM.match(value):
            raise ValueError("must be HH:MM, 24-hour")
        return value


class Channels(BaseModel):
    model_config = ConfigDict(extra="forbid")

    in_app: bool = True
    email: bool = False


class NotificationPrefs(BaseModel):
    """
    The stored document. New fields get defaults here, so old rows stay valid
    without a migration. The email fields are in place for when a mail service
    is chosen (SCRUM-188); until then nothing is emailed.
    """

    model_config = ConfigDict(extra="forbid")

    events: list[str] = Field(default_factory=lambda: ["alert.confirmed"])
    channels: Channels = Field(default_factory=Channels)
    email_mode: Literal["immediate", "hourly_digest", "daily_digest"] = "immediate"
    quiet_hours: QuietHours = Field(default_factory=QuietHours)
    digest_at: str = "07:00"

    @field_validator("events")
    @classmethod
    def _known_events(cls, events: list[str]) -> list[str]:
        unknown = sorted(set(events) - set(EVENT_PERMISSIONS))
        if unknown:
            raise ValueError(f"unknown events: {unknown}")
        return sorted(set(events))

    @field_validator("digest_at")
    @classmethod
    def _digest_hh_mm(cls, value: str) -> str:
        return QuietHours._hh_mm(value)


def allowed_events(role: str) -> list[str]:
    perms = permissions_for(role)
    return [event for event, needs in EVENT_PERMISSIONS.items() if needs in perms]


def role_defaults(role: str) -> NotificationPrefs:
    """
    What a user gets before their first save. Email stays off by default while
    email is deferred, and because whether operators get it on by default is
    still an open question (HLD §16).
    """
    events = ["alert.confirmed", "threshold.changed"] if role == "admin" else ["alert.confirmed"]
    return NotificationPrefs(events=[event for event in events if event in allowed_events(role)])


@cache
def timezones() -> frozenset[str]:
    return frozenset(zoneinfo.available_timezones())


class Effective(BaseModel):
    theme: Theme
    timezone: str | None
    notifications: NotificationPrefs


def effective(user: User, row: UserPreferences | None) -> Effective:
    """The stored row over the role's defaults. Events the user's current role
    no longer allows are dropped, so a demotion takes effect with no edit."""
    if row is None:
        return Effective(theme="system", timezone=None, notifications=role_defaults(user.role))
    notifications = NotificationPrefs.model_validate(row.notifications)
    allowed = set(allowed_events(user.role))
    notifications.events = [event for event in notifications.events if event in allowed]
    return Effective(theme=row.theme, timezone=row.timezone, notifications=notifications)
