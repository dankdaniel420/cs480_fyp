"""how a label was made: a person's own call, or a click on a suggestion

`basis` is `suggested` when the operator confirmed the "breach followed" pre-fill, so the scorecard can say how
many labels were one-click confirmations. Existing rows are `operator`: nothing was suggested before this.

Revision ID: 0013
Revises: 0012
"""

import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

TABLES = ("verdict_feedback", "verdict_feedback_history")


def upgrade() -> None:
    for table in TABLES:
        op.add_column(table, sa.Column("basis", sa.String(), nullable=False, server_default="operator"))
        op.create_check_constraint(f"ck_{table}_basis", table, "basis IN ('operator', 'suggested')")


def downgrade() -> None:
    for table in TABLES:
        op.drop_constraint(f"ck_{table}_basis", table, type_="check")
        op.drop_column(table, "basis")
