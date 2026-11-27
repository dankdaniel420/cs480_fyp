"""incidents.reopened_at: when a person last took a resolved incident back to open

The quiet rule measures from the later of the last flag and this, so a reopened incident does not
close again at once.

Revision ID: 0015
Revises: 0014
"""

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("incidents", sa.Column("reopened_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("incidents", "reopened_at")
