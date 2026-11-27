"""
Postgres: the table, and the connection to it.

Evidence, contributions and peers are JSON columns. They are read and written
whole, never queried field by field, so separate tables would add joins for
nothing.
"""

import uuid
from datetime import datetime
from functools import lru_cache

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, create_engine, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from app.config import settings

CAUSES = (
    "cpu_saturation",
    "memory_pressure",
    "disk_io",
    "scheduled_job",
    "application_error",
    "unknown",
)


class Base(DeclarativeBase):
    pass


class RCARow(Base):
    """Constraints mirror the API types, so a bad write fails in the database too."""

    __tablename__ = "rca_results"
    __table_args__ = (
        CheckConstraint("confidence IN ('low', 'medium', 'high')", name="ck_rca_confidence"),
        CheckConstraint("source IN ('llm', 'template')", name="ck_rca_source"),
        CheckConstraint("likely_cause IN " + str(CAUSES), name="ck_rca_likely_cause"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # Unique: one RCA per alert (= judge verdict id). Migration 0002.
    alert_id: Mapped[str] = mapped_column(String, nullable=False, unique=True, index=True)
    host: Mapped[str] = mapped_column(String, nullable=False, index=True)
    summary: Mapped[str] = mapped_column(String, nullable=False)
    likely_cause: Mapped[str] = mapped_column(String, nullable=False)
    evidence: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    confidence: Mapped[str] = mapped_column(String, nullable=False)
    suggested_action: Mapped[str] = mapped_column(String, nullable=False)
    peers_at_risk: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    agent_contributions: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    source: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    # Set by POST /demo/reset: hidden from default reads, never deleted. Migration 0003.
    reset_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RCARatingRow(Base):
    """One current rating per RCA. Migration 0004. The audit log holds its history."""

    __tablename__ = "rca_ratings"
    __table_args__ = (
        CheckConstraint("rating IN ('right', 'wrong')", name="ck_rca_rating"),
        CheckConstraint("correct_cause IN " + str(CAUSES), name="ck_rca_rating_cause"),
        CheckConstraint("rating = 'wrong' OR correct_cause IS NULL", name="ck_rca_rating_cause_only_when_wrong"),
    )

    rca_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rca_results.id", ondelete="CASCADE"), primary_key=True
    )
    rating: Mapped[str] = mapped_column(String, nullable=False)
    correct_cause: Mapped[str | None] = mapped_column(String, nullable=True)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    actor_id: Mapped[str] = mapped_column(String, nullable=False)
    actor_name: Mapped[str] = mapped_column(String, nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


@lru_cache(maxsize=1)
def get_session_factory() -> sessionmaker:
    """One engine, built on first use, so the service starts without a database."""
    if not settings.database_url:
        raise RuntimeError("DATABASE_URL is not set")
    engine = create_engine(settings.database_url, pool_pre_ping=True)
    return sessionmaker(bind=engine, expire_on_commit=False)
