"""
Breach episodes: one (host, metric) story, a forecast warning and the breach the readings later show, in data
time. At most one is pending per series and one per breach onset, enforced by partial unique indexes.
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Float, Index, Integer, String, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class BreachEpisodeRow(Base):
    __tablename__ = "breach_episodes"
    __table_args__ = (
        CheckConstraint("outcome IN ('pending', 'predicted', 'not_predicted', 'no_breach')", name="ck_breach_episodes_outcome"),
        CheckConstraint(
            "(outcome = 'predicted') = (lead_minutes IS NOT NULL) AND (lead_minutes IS NULL OR lead_minutes > 0)",
            name="ck_breach_episodes_lead",
        ),
        CheckConstraint(
            "(outcome IN ('predicted', 'not_predicted')) = (breach_at IS NOT NULL)", name="ck_breach_episodes_breach"
        ),
        CheckConstraint(
            "outcome NOT IN ('pending', 'predicted', 'no_breach') OR predicted_at IS NOT NULL",
            name="ck_breach_episodes_warning",
        ),
        Index("uq_breach_episodes_pending", "host", "metric", unique=True, postgresql_where=text("outcome = 'pending'")),
        Index(
            "uq_breach_episodes_breach",
            "host",
            "metric",
            "breach_at",
            unique=True,
            postgresql_where=text("breach_at IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    host: Mapped[str] = mapped_column(String, nullable=False)
    metric: Mapped[str] = mapped_column(String, nullable=False)
    outcome: Mapped[str] = mapped_column(String, nullable=False)
    horizon_h: Mapped[int] = mapped_column(Integer, nullable=False)
    threshold: Mapped[float | None] = mapped_column(Float)
    predicted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    predicted_chance: Mapped[float | None] = mapped_column(Float)
    peak_chance: Mapped[float | None] = mapped_column(Float)
    last_flagged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source_id: Mapped[str | None] = mapped_column(String)
    breach_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lead_minutes: Mapped[int | None] = mapped_column(Integer)
    # The MetricForecast of the batch that opened the warning, written once; NULL with no warning, or before 0012.
    warning_forecast: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
