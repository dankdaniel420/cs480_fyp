"""create rca_results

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

CAUSES = (
    "cpu_saturation",
    "memory_pressure",
    "disk_io",
    "scheduled_job",
    "application_error",
    "unknown",
)


def upgrade() -> None:
    op.create_table(
        "rca_results",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("alert_id", sa.String(), nullable=False),
        sa.Column("host", sa.String(), nullable=False),
        sa.Column("summary", sa.String(), nullable=False),
        sa.Column("likely_cause", sa.String(), nullable=False),
        sa.Column("evidence", postgresql.JSONB(), nullable=False),
        sa.Column("confidence", sa.String(), nullable=False),
        sa.Column("suggested_action", sa.String(), nullable=False),
        sa.Column("peers_at_risk", postgresql.JSONB(), nullable=False),
        sa.Column("agent_contributions", postgresql.JSONB(), nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("confidence IN ('low', 'medium', 'high')", name="ck_rca_confidence"),
        sa.CheckConstraint("source IN ('llm', 'template')", name="ck_rca_source"),
        sa.CheckConstraint(f"likely_cause IN {CAUSES}", name="ck_rca_likely_cause"),
    )
    op.create_index("ix_rca_results_alert_id", "rca_results", ["alert_id"])
    op.create_index("ix_rca_results_host", "rca_results", ["host"])
    op.create_index("ix_rca_results_created_at", "rca_results", ["created_at"])


def downgrade() -> None:
    op.drop_table("rca_results")
