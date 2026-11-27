"""hide, not delete, what a demo reset clears

reset_at is set on simulated verdicts and incidents by POST /demo/reset. Default reads leave such
rows out; they stay for the report's statistics and inspection.

Revision ID: 0009
Revises: 0008
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ("judge_results", "incidents"):
        op.add_column(table, sa.Column("reset_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    for table in ("incidents", "judge_results"):
        op.drop_column(table, "reset_at")
