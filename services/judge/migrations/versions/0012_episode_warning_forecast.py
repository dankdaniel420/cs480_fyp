"""the forecast as it stood when a warning was raised

The report draws the band the forecasting service had drawn when it first warned, against the readings that
followed. The judge holds only each host's newest forecast, so the opening batch's MetricForecast is kept on
its episode, once, as JSON. No backfill: episodes opened earlier have none.

Revision ID: 0012
Revises: 0011
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("breach_episodes", sa.Column("warning_forecast", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("breach_episodes", "warning_forecast")
