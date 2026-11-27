"""one RCA per alert: unique index on rca_results.alert_id

Revision ID: 0002
Revises: 0001
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Keep the newest RCA per alert before the unique index goes on, in case
    # the old check-then-insert race already stored a duplicate.
    op.execute(
        """
        DELETE FROM rca_results a
        USING rca_results b
        WHERE a.alert_id = b.alert_id
          AND (a.created_at, a.id::text) < (b.created_at, b.id::text)
        """
    )
    op.drop_index("ix_rca_results_alert_id", table_name="rca_results")
    op.create_index("ix_rca_results_alert_id", "rca_results", ["alert_id"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_rca_results_alert_id", table_name="rca_results")
    op.create_index("ix_rca_results_alert_id", "rca_results", ["alert_id"])
