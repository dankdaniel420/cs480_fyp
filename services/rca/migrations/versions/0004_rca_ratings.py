"""rca_ratings: one current right/wrong rating per RCA (HLD rca-feedback §5)

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

CAUSES = ("cpu_saturation", "memory_pressure", "disk_io", "scheduled_job", "application_error", "unknown")


def upgrade() -> None:
    op.create_table(
        "rca_ratings",
        sa.Column("rca_id", UUID(as_uuid=True), sa.ForeignKey("rca_results.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("rating", sa.String(), nullable=False),
        sa.Column("correct_cause", sa.String(), nullable=True),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("actor_id", sa.String(), nullable=False),
        sa.Column("actor_name", sa.String(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("rating IN ('right', 'wrong')", name="ck_rca_rating"),
        sa.CheckConstraint("correct_cause IN " + str(CAUSES), name="ck_rca_rating_cause"),
        sa.CheckConstraint("rating = 'wrong' OR correct_cause IS NULL", name="ck_rca_rating_cause_only_when_wrong"),
    )


def downgrade() -> None:
    op.drop_table("rca_ratings")
