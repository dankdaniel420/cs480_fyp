"""judge results

Revision ID: 0001
Revises:
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "judge_results",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("host", sa.String(), nullable=False),
        sa.Column("verdict", sa.String(), nullable=False),
        sa.Column("reason", sa.String(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("source_service", sa.String(), nullable=False),
        sa.Column("source_id", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "verdict IN ('confirmed', 'inconclusive', 'false_positive')",
            name="ck_judge_results_verdict",
        ),
        sa.CheckConstraint(
            "source_service IN ('detection', 'prediction')",
            name="ck_judge_results_source_service",
        ),
    )
    op.create_index("ix_judge_results_host", "judge_results", ["host"])
    op.create_index("ix_judge_results_source_id", "judge_results", ["source_id"])
    op.create_index("ix_judge_results_created_at", "judge_results", ["created_at"])


def downgrade() -> None:
    op.drop_table("judge_results")
