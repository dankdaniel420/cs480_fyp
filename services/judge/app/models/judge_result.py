import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Float, ForeignKey, Integer, String, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class JudgeResultRow(Base):
    """Stored verdicts. Constraints mirror the API's literal types, so a bad
    write fails in the database too, not only in pydantic."""

    __tablename__ = "judge_results"
    __table_args__ = (
        CheckConstraint(
            "verdict IN ('confirmed', 'inconclusive')",
            name="ck_judge_results_verdict",
        ),
        CheckConstraint(
            "source_service IN ('detection', 'prediction', 'forecasting')",
            name="ck_judge_results_source_service",
        ),
        CheckConstraint("(acknowledged_at IS NULL) = (acknowledged_by IS NULL)", name="ck_ack_complete"),
        CheckConstraint(
            "incident_event IS NULL OR incident_event IN ('opened', 'escalated', 'repeat')",
            name="ck_judge_results_incident_event",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    host: Mapped[str] = mapped_column(String, nullable=False, index=True)
    verdict: Mapped[str] = mapped_column(String, nullable=False)
    reason: Mapped[str] = mapped_column(String, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    # The threshold-comparable input the judge used. NULL for verdicts written
    # before this column existed; the suggestion engine reads it as unknown.
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    source_service: Mapped[str] = mapped_column(String, nullable=False)
    source_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    policy_version: Mapped[int | None] = mapped_column(Integer, ForeignKey("judge_policy.version"))
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The gateway user's id (the token's sub) and name, stamped from the verified token.
    acknowledged_by: Mapped[str | None] = mapped_column(String)
    acknowledged_by_name: Mapped[str | None] = mapped_column(String)
    acknowledgement_note: Mapped[str | None] = mapped_column(String(500))
    # NULL on verdicts from before incidents (migration 0007).
    incident_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("incidents.id"), index=True)
    incident_event: Mapped[str | None] = mapped_column(String)
    simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    # Set by a demo reset: the row is kept for statistics but hidden from default reads.
    reset_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Data time of the flagged bucket; NULL before migration 0010.
    observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Stored while its host was snoozed (and it did not break through): the notifier skips it.
    muted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))


class JudgePolicyRow(Base):
    """Append-only: a trigger refuses UPDATE and DELETE (migration 0005)."""

    __tablename__ = "judge_policy"

    version: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    policy: Mapped[dict] = mapped_column(JSONB, nullable=False)
    # None for the system seed.
    changed_by: Mapped[str | None] = mapped_column(String)
    changed_by_name: Mapped[str] = mapped_column(String, nullable=False)
    reason: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
