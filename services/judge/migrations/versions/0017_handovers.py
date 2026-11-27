"""handovers: a note for the next shift, with the summary as its author saw it

Revision ID: 0017
Revises: 0016
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "handovers",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("by_id", sa.String(), nullable=False),
        sa.Column("by_name", sa.String(), nullable=False),
        sa.Column("since", sa.DateTime(timezone=True), nullable=False),
        sa.Column("note", sa.String(2000), nullable=False),
        sa.Column("summary", postgresql.JSONB(), nullable=False),
    )
    op.create_index("ix_handovers_created_at", "handovers", [sa.text("created_at DESC")])


def downgrade() -> None:
    op.drop_index("ix_handovers_created_at", table_name="handovers")
    op.drop_table("handovers")
