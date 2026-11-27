"""create predictions and model_versions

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

STATUSES = ("training", "candidate", "current", "retired", "failed")


def upgrade() -> None:
    op.create_table(
        "predictions",
        sa.Column("time", sa.DateTime(timezone=True), primary_key=True),
        sa.Column("host", sa.String(), primary_key=True),
        sa.Column("model_version", sa.String(), primary_key=True),
        sa.Column("cpu", sa.Boolean(), nullable=False),
        sa.Column("iowait", sa.Boolean(), nullable=False),
        sa.Column("load", sa.Boolean(), nullable=False),
        sa.Column("swap", sa.Boolean(), nullable=False),
        sa.Column("flagged", sa.Boolean(), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
    )
    # Evaluation reads one model's rows over a time window.
    op.create_index("ix_predictions_model_version_time", "predictions", ["model_version", "time"])
    op.create_table(
        "model_versions",
        sa.Column("version", sa.String(), primary_key=True),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("trained_from", sa.DateTime(timezone=True)),
        sa.Column("trained_to", sa.DateTime(timezone=True)),
        sa.Column("holdout", postgresql.JSONB()),
        sa.Column("error", sa.String()),
        sa.Column("promoted_at", sa.DateTime(timezone=True)),
        sa.Column("promoted_by", sa.String()),
        sa.CheckConstraint(f"status IN {STATUSES}", name="ck_model_versions_status"),
    )


def downgrade() -> None:
    op.drop_table("model_versions")
    op.drop_table("predictions")
