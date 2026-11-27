"""operator feedback on verdicts

One current label per verdict (`verdict_feedback`) and an append-only revision
per change (`verdict_feedback_history`). Deleting a verdict removes its
feedback, matching the existing retention convention.

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

LABEL_CHECK = "label IN ('real_incident', 'false_alarm')"


def upgrade() -> None:
    op.create_table(
        "verdict_feedback",
        sa.Column("verdict_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("label", sa.String(), nullable=False),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.Column("actor_id", sa.String(), nullable=False),
        sa.Column("actor_name", sa.String(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["verdict_id"], ["judge_results.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("verdict_id"),
        sa.CheckConstraint(LABEL_CHECK, name="ck_verdict_feedback_label"),
    )
    op.create_table(
        "verdict_feedback_history",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("verdict_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(), nullable=False),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.Column("actor_id", sa.String(), nullable=False),
        sa.Column("actor_name", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["verdict_id"], ["judge_results.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(LABEL_CHECK, name="ck_verdict_feedback_history_label"),
        sa.UniqueConstraint("verdict_id", "revision", name="uq_verdict_feedback_history_revision"),
    )
    op.create_index("ix_verdict_feedback_history_verdict_id", "verdict_feedback_history", ["verdict_id"])


def downgrade() -> None:
    op.drop_index("ix_verdict_feedback_history_verdict_id", table_name="verdict_feedback_history")
    op.drop_table("verdict_feedback_history")
    op.drop_table("verdict_feedback")
