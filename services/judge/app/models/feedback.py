"""
Feedback storage. `verdict_feedback` holds one current label per verdict;
`verdict_feedback_history` retains every revision, appended in the same
transaction as the current row so relabelling stays reconstructable.

The history table is the audit record: one immutable row per label change with
the trusted actor and the time it was set. It is never used for label counts —
counts read the current row only.
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

LABEL_CHECK = "label IN ('real_incident', 'false_alarm')"
BASIS_CHECK = "basis IN ('operator', 'suggested')"


class VerdictFeedbackRow(Base):
    """The current label for a verdict. One row per verdict."""

    __tablename__ = "verdict_feedback"
    __table_args__ = (
        CheckConstraint(LABEL_CHECK, name="ck_verdict_feedback_label"),
        CheckConstraint(BASIS_CHECK, name="ck_verdict_feedback_basis"),
    )

    verdict_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("judge_results.id", ondelete="CASCADE"),
        primary_key=True,
    )
    label: Mapped[str] = mapped_column(String, nullable=False)
    note: Mapped[str | None] = mapped_column(String(500))
    basis: Mapped[str] = mapped_column(String, nullable=False, default="operator", server_default="operator")
    actor_id: Mapped[str] = mapped_column(String, nullable=False)
    actor_name: Mapped[str] = mapped_column(String, nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class VerdictFeedbackRevisionRow(Base):
    """One immutable revision of a verdict's feedback."""

    __tablename__ = "verdict_feedback_history"
    __table_args__ = (
        CheckConstraint(LABEL_CHECK, name="ck_verdict_feedback_history_label"),
        CheckConstraint(BASIS_CHECK, name="ck_verdict_feedback_history_basis"),
        UniqueConstraint("verdict_id", "revision", name="uq_verdict_feedback_history_revision"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    verdict_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("judge_results.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    label: Mapped[str] = mapped_column(String, nullable=False)
    note: Mapped[str | None] = mapped_column(String(500))
    basis: Mapped[str] = mapped_column(String, nullable=False, default="operator", server_default="operator")
    actor_id: Mapped[str] = mapped_column(String, nullable=False)
    actor_name: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
