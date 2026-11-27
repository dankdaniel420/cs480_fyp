"""flag verdicts and incidents from the demo incident injector as simulated

The judge derives it from source_id (injected batches carry "inject-"), so an
injected flag never merges into a real incident: open incidents are now unique
per host and simulated flag.

Revision ID: 0008
Revises: 0007
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ("judge_results", "incidents"):
        op.add_column(table, sa.Column("simulated", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    op.drop_index("uq_incidents_open_host", "incidents")
    op.create_index(
        "uq_incidents_open_host_simulated",
        "incidents",
        ["host", "simulated"],
        unique=True,
        postgresql_where=sa.text("status = 'open'"),
    )


def downgrade() -> None:
    op.drop_index("uq_incidents_open_host_simulated", "incidents")
    # Simulated rows would break the per-host index, so they go first.
    op.execute("DELETE FROM judge_results WHERE simulated")
    op.execute("DELETE FROM incidents WHERE simulated")
    op.create_index("uq_incidents_open_host", "incidents", ["host"], unique=True, postgresql_where=sa.text("status = 'open'"))
    op.drop_column("incidents", "simulated")
    op.drop_column("judge_results", "simulated")
