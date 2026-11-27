"""
Incidents: one host's run of flags. At most one is open per host and simulated flag, enforced by
a partial unique index, so two flags racing for the same host can't open two.
"""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Float, Index, Integer, String, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class IncidentRow(Base):
    __tablename__ = "incidents"
    __table_args__ = (
        CheckConstraint("status IN ('open', 'resolved')", name="ck_incidents_status"),
        CheckConstraint("severity IN ('confirmed', 'inconclusive')", name="ck_incidents_severity"),
        CheckConstraint("resolution IS NULL OR resolution IN ('quiet', 'manual')", name="ck_incidents_resolution"),
        CheckConstraint("(status = 'resolved') = (resolved_at IS NOT NULL)", name="ck_incidents_resolved_complete"),
        CheckConstraint("(acknowledged_at IS NULL) = (acknowledged_by IS NULL)", name="ck_incidents_ack_complete"),
        Index("uq_incidents_open_host_simulated", "host", "simulated", unique=True, postgresql_where=text("status = 'open'")),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    host: Mapped[str] = mapped_column(String, nullable=False, index=True)
    status: Mapped[str] = mapped_column(String, nullable=False)
    severity: Mapped[str] = mapped_column(String, nullable=False)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_flag_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    flag_count: Mapped[int] = mapped_column(Integer, nullable=False)
    peak_score: Mapped[float] = mapped_column(Float, nullable=False)
    notified_score: Mapped[float] = mapped_column(Float, nullable=False)
    sources: Mapped[list] = mapped_column(JSONB, nullable=False)
    lead_verdict_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    acknowledged_by: Mapped[str | None] = mapped_column(String)
    acknowledged_by_name: Mapped[str | None] = mapped_column(String)
    acknowledgement_note: Mapped[str | None] = mapped_column(String(500))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolution: Mapped[str | None] = mapped_column(String)
    resolved_by_name: Mapped[str | None] = mapped_column(String)
    # Set by a demo reset: the row is kept for statistics but hidden from default reads.
    reset_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    first_observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Set when a person reopens it; the quiet period counts from the later of this and the last flag.
    reopened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
