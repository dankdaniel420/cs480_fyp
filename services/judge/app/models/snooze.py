"""A host's snooze: one row per host, replaced by a new snooze, ignored once `until` has passed."""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, String, false, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class HostSnoozeRow(Base):
    __tablename__ = "host_snoozes"

    host: Mapped[str] = mapped_column(String, primary_key=True)
    until: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    by_id: Mapped[str] = mapped_column(String, nullable=False)
    by_name: Mapped[str] = mapped_column(String, nullable=False)
    # Set on a simulated incident: a demo reset deletes it.
    simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
