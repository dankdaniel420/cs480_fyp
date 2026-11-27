"""breach episodes: did the forecast see a breach coming

One row per (host, metric) story: a forecast warning, the sustained breach the readings later show, or
both, with the lead time between them in data time. Derived from the forecasts the judge already receives,
so no backfill: episodes start from the first batch after this migration.

Revision ID: 0011
Revises: 0010
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "breach_episodes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("host", sa.String(), nullable=False),
        sa.Column("metric", sa.String(), nullable=False),
        sa.Column("outcome", sa.String(), nullable=False),
        sa.Column("horizon_h", sa.Integer(), nullable=False),
        sa.Column("threshold", sa.Float()),
        sa.Column("predicted_at", sa.DateTime(timezone=True)),
        sa.Column("predicted_chance", sa.Float()),
        sa.Column("peak_chance", sa.Float()),
        sa.Column("last_flagged_at", sa.DateTime(timezone=True)),
        sa.Column("source_id", sa.String()),
        sa.Column("breach_at", sa.DateTime(timezone=True)),
        sa.Column("lead_minutes", sa.Integer()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "outcome IN ('pending', 'predicted', 'not_predicted', 'no_breach')", name="ck_breach_episodes_outcome"
        ),
        sa.CheckConstraint(
            "(outcome = 'predicted') = (lead_minutes IS NOT NULL) AND (lead_minutes IS NULL OR lead_minutes > 0)",
            name="ck_breach_episodes_lead",
        ),
        sa.CheckConstraint(
            "(outcome IN ('predicted', 'not_predicted')) = (breach_at IS NOT NULL)", name="ck_breach_episodes_breach"
        ),
        sa.CheckConstraint(
            "outcome NOT IN ('pending', 'predicted', 'no_breach') OR predicted_at IS NOT NULL",
            name="ck_breach_episodes_warning",
        ),
    )
    op.create_index(
        "uq_breach_episodes_pending",
        "breach_episodes",
        ["host", "metric"],
        unique=True,
        postgresql_where=sa.text("outcome = 'pending'"),
    )
    op.create_index(
        "uq_breach_episodes_breach",
        "breach_episodes",
        ["host", "metric", "breach_at"],
        unique=True,
        postgresql_where=sa.text("breach_at IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_table("breach_episodes")  # takes its indexes with it
