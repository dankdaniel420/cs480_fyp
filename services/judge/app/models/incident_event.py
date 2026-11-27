"""
What people did to an incident, one immutable row each: acknowledged, commented, resolved...
Facts other tables already hold (flags, labels, quiet closes) are derived on read, not stored here.
A trigger (migration 0014) refuses UPDATE and DELETE.
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

STORED_KINDS = (
    "acknowledged",
    "unacknowledged",
    "assigned",
    "commented",
    "resolved",
    "reopened",
    "snoozed",
    "unsnoozed",
)


class IncidentEventRow(Base):
    __tablename__ = "incident_events"
    __table_args__ = (
        CheckConstraint("kind IN (" + ",".join(f"'{k}'" for k in STORED_KINDS) + ")", name="ck_incident_events_kind"),
        Index("ix_incident_events_incident_at", "incident_id", "at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    incident_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("incidents.id"), nullable=False)
    kind: Mapped[str] = mapped_column(String, nullable=False)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    actor_id: Mapped[str | None] = mapped_column(String)
    actor_name: Mapped[str | None] = mapped_column(String)
    note: Mapped[str | None] = mapped_column(String(1000))
    meta: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
