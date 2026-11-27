"""host_snoozes and judge_results.muted: quieten a noisy host for 1, 4 or 24 hours

One row per host; a new snooze replaces the old one, and a snooze past its `until` is simply not active.
`muted` marks a verdict stored while its host was snoozed, so the notifier can skip it without the
verdict losing its real `incident_event`.

Revision ID: 0016
Revises: 0015
"""

import sqlalchemy as sa
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "host_snoozes",
        sa.Column("host", sa.String(), primary_key=True),
        sa.Column("until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("by_id", sa.String(), nullable=False),
        sa.Column("by_name", sa.String(), nullable=False),
        # Set on a simulated incident: a demo reset takes it away with the rest of the demo state.
        sa.Column("simulated", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.add_column("judge_results", sa.Column("muted", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("judge_results", "muted")
    op.drop_table("host_snoozes")
