"""incident_events: what people did to an incident, append-only

Only human actions are stored; flags, label revisions and quiet closes are derived on read
(domain/activity.py). A trigger refuses UPDATE and DELETE, as for judge_policy. The two human facts
an incident row still holds, its owner and a manual resolution, are back-filled; older
un-acknowledgements were never stored.

Revision ID: 0014
Revises: 0013
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None

KINDS = "'acknowledged','unacknowledged','assigned','commented','resolved','reopened','snoozed','unsnoozed'"


def upgrade() -> None:
    op.create_table(
        "incident_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("incident_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("actor_id", sa.String(), nullable=True),
        sa.Column("actor_name", sa.String(), nullable=True),
        sa.Column("note", sa.String(length=1000), nullable=True),
        sa.Column("meta", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["incident_id"], ["incidents.id"]),
        sa.CheckConstraint(f"kind IN ({KINDS})", name="ck_incident_events_kind"),
    )
    op.create_index("ix_incident_events_incident_at", "incident_events", ["incident_id", "at"])
    op.execute(
        """
        CREATE FUNCTION incident_events_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          RAISE EXCEPTION 'incident_events is append-only';
        END $$
        """
    )
    op.execute(
        "CREATE TRIGGER incident_events_append_only BEFORE UPDATE OR DELETE ON incident_events "
        "FOR EACH ROW EXECUTE FUNCTION incident_events_append_only()"
    )
    op.execute(
        """
        INSERT INTO incident_events (id, incident_id, kind, at, actor_id, actor_name, note)
        SELECT gen_random_uuid(), id, 'acknowledged', acknowledged_at, acknowledged_by,
               acknowledged_by_name, acknowledgement_note
        FROM incidents WHERE acknowledged_at IS NOT NULL
        """
    )
    op.execute(
        """
        INSERT INTO incident_events (id, incident_id, kind, at, actor_name)
        SELECT gen_random_uuid(), id, 'resolved', resolved_at, resolved_by_name
        FROM incidents WHERE resolution = 'manual'
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER incident_events_append_only ON incident_events")
    op.execute("DROP FUNCTION incident_events_append_only()")
    op.drop_table("incident_events")
