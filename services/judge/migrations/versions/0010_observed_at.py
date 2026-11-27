"""the data time each verdict was about

The model services send observed_at, the bucket they flagged. Verdicts and incidents carry the wall
clock, which runs months ahead of the replayed data, so without it nobody can show the readings an
incident was about. Incidents keep the earliest and latest of their flags'. No backfill: older rows
stay NULL.

Revision ID: 0010
Revises: 0009
"""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("judge_results", sa.Column("observed_at", sa.DateTime(timezone=True), nullable=True))
    for column in ("first_observed_at", "last_observed_at"):
        op.add_column("incidents", sa.Column(column, sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    for column in ("last_observed_at", "first_observed_at"):
        op.drop_column("incidents", column)
    op.drop_column("judge_results", "observed_at")
