"""A handover: the author's note and the summary exactly as they saw it (later labels do not rewrite it)."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Index, String, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class HandoverRow(Base):
    __tablename__ = "handovers"
    __table_args__ = (Index("ix_handovers_created_at", text("created_at DESC")),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    by_id: Mapped[str] = mapped_column(String, nullable=False)
    by_name: Mapped[str] = mapped_column(String, nullable=False)
    since: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    note: Mapped[str] = mapped_column(String(2000), nullable=False)
    summary: Mapped[dict] = mapped_column(JSONB, nullable=False)
