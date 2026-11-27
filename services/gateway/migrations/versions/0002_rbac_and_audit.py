"""roles and permissions: ops -> operator, append-only audit_events

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # One transaction: the rename and the constraint swap land together.
    op.drop_constraint("ck_users_role", "users", type_="check")
    op.execute("UPDATE users SET role = 'operator' WHERE role = 'ops'")
    op.create_check_constraint("ck_users_role", "users", "role IN ('admin', 'operator', 'viewer')")

    op.create_table(
        "audit_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("request_id", sa.String),
        sa.Column("actor_id", postgresql.UUID(as_uuid=True)),
        sa.Column("actor_username", sa.String),
        sa.Column("actor_role", sa.String),
        sa.Column("action", sa.String, nullable=False),
        sa.Column("target_type", sa.String),
        sa.Column("target_id", sa.String),
        sa.Column("outcome", sa.String, nullable=False),
        sa.Column("detail", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("ip", sa.String),
        sa.Column("user_agent", sa.String),
        sa.CheckConstraint("outcome IN ('success', 'denied', 'failed')", name="ck_audit_events_outcome"),
    )
    op.create_index("ix_audit_events_occurred_at", "audit_events", ["occurred_at"])
    op.create_index("ix_audit_events_actor", "audit_events", ["actor_id", "occurred_at"])
    op.create_index("ix_audit_events_target", "audit_events", ["target_type", "target_id"])

    # Append-only. In Azure the app's role also gets only INSERT, SELECT here;
    # retention purges run under a separate maintenance role.
    op.execute(
        """
        CREATE FUNCTION audit_events_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          RAISE EXCEPTION 'audit_events is append-only';
        END $$
        """
    )
    op.execute(
        "CREATE TRIGGER audit_events_append_only BEFORE UPDATE OR DELETE ON audit_events "
        "FOR EACH ROW EXECUTE FUNCTION audit_events_append_only()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER audit_events_append_only ON audit_events")
    op.execute("DROP FUNCTION audit_events_append_only()")
    op.drop_table("audit_events")
    op.drop_constraint("ck_users_role", "users", type_="check")
    op.execute("UPDATE users SET role = 'ops' WHERE role = 'operator'")
    op.create_check_constraint("ck_users_role", "users", "role IN ('admin', 'ops', 'viewer')")
