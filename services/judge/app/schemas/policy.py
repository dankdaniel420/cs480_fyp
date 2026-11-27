"""
The judge's policy: the rules it judges by, as a versioned document. Every
change is a new version; nothing is edited in place. When the judge needs more
knobs they become new fields here, with no migration and no new endpoint.
"""

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.domain.policy import HostOverrides, validate_host_overrides


class PolicyDocument(BaseModel):
    """Schema v1. Both ends exclusive: 0 confirms everything and 1 confirms
    nothing, and both are outages in disguise."""

    model_config = ConfigDict(extra="forbid")

    confirm_threshold: float = Field(gt=0.0, lt=1.0)
    # Per-host thresholds (SCRUM-193); a host without one uses the global.
    host_overrides: HostOverrides = Field(default_factory=dict)

    @field_validator("host_overrides", mode="before")
    @classmethod
    def _strict_overrides(cls, value: object) -> HostOverrides:
        return validate_host_overrides(value)  # type: ignore[arg-type]


class PolicyUpdate(PolicyDocument):
    """What an admin PUTs. `expected_version` is the version they edited, so a
    colleague's save in between is a 409 instead of a silent overwrite."""

    expected_version: int = Field(ge=1)
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=500)]


class Policy(BaseModel):
    version: int
    policy: PolicyDocument
    changed_by: str | None
    changed_by_name: str
    reason: str
    created_at: datetime
