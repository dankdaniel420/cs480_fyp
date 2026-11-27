"""profile and settings: users.email, user_preferences, the in-app inbox

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Set by an admin; null means in-app notifications only.
    op.add_column("users", sa.Column("email", sa.String, nullable=True))
    op.create_unique_constraint("uq_users_email", "users", ["email"])

    # No row means the role's defaults; the row appears on the first save.
    op.create_table(
        "user_preferences",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("theme", sa.String, nullable=False, server_default="system"),
        sa.Column("timezone", sa.String, nullable=True),
        sa.Column("notifications", postgresql.JSONB, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("theme IN ('light', 'dark', 'system')", name="ck_user_preferences_theme"),
    )

    op.create_table(
        "notifications",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("event", sa.String, nullable=False),
        sa.Column("subject_id", sa.String, nullable=False),
        sa.Column("title", sa.String, nullable=False),
        sa.Column("body", sa.String, nullable=False),
        sa.Column("link", sa.String, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_notifications_unread",
        "notifications",
        ["user_id", sa.text("created_at DESC")],
        postgresql_where=sa.text("read_at IS NULL"),
    )
    op.create_index("ix_notifications_user", "notifications", ["user_id", sa.text("created_at DESC")])

    # The primary key makes fan-out exactly-once per user, subject and channel,
    # however often a batch is replayed or however many workers run.
    op.create_table(
        "notification_deliveries",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("event", sa.String, nullable=False),
        sa.Column("subject_id", sa.String, nullable=False),
        sa.Column("channel", sa.String, nullable=False),
        sa.Column("status", sa.String, nullable=False),
        sa.Column("attempts", sa.SmallInteger, nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("user_id", "event", "subject_id", "channel"),
        sa.CheckConstraint("channel IN ('in_app', 'email')", name="ck_notification_deliveries_channel"),
        sa.CheckConstraint(
            "status IN ('pending', 'sent', 'digested', 'suppressed', 'failed')", name="ck_notification_deliveries_status"
        ),
    )

    op.create_table(
        "notifier_cursor",
        sa.Column("name", sa.String, primary_key=True),
        sa.Column("position", sa.String, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("notifier_cursor")
    op.drop_table("notification_deliveries")
    op.drop_index("ix_notifications_user", table_name="notifications")
    op.drop_index("ix_notifications_unread", table_name="notifications")
    op.drop_table("notifications")
    op.drop_table("user_preferences")
    op.drop_constraint("uq_users_email", "users", type_="unique")
    op.drop_column("users", "email")
