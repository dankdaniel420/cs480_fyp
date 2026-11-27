"""group verdicts into incidents

A model flags a host every cadence while a breach is coming. Each verdict now
belongs to its host's incident, and records whether it opened it, escalated it,
or repeated it, so the notifier, RCA and dashboard deal in incidents, not repeats.
Verdicts from before this keep incident_id NULL.

Revision ID: 0007
Revises: 0006
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "incidents",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("host", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("severity", sa.String(), nullable=False),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_flag_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("flag_count", sa.Integer(), nullable=False),
        sa.Column("peak_score", sa.Float(), nullable=False),
        sa.Column("notified_score", sa.Float(), nullable=False),
        sa.Column("sources", postgresql.JSONB(), nullable=False),
        sa.Column("lead_verdict_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("acknowledged_by", sa.String(), nullable=True),
        sa.Column("acknowledged_by_name", sa.String(), nullable=True),
        sa.Column("acknowledgement_note", sa.String(length=500), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolution", sa.String(), nullable=True),
        sa.Column("resolved_by_name", sa.String(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint("status IN ('open', 'resolved')", name="ck_incidents_status"),
        sa.CheckConstraint("severity IN ('confirmed', 'inconclusive')", name="ck_incidents_severity"),
        sa.CheckConstraint("resolution IS NULL OR resolution IN ('quiet', 'manual')", name="ck_incidents_resolution"),
        sa.CheckConstraint("(status = 'resolved') = (resolved_at IS NOT NULL)", name="ck_incidents_resolved_complete"),
        sa.CheckConstraint("(acknowledged_at IS NULL) = (acknowledged_by IS NULL)", name="ck_incidents_ack_complete"),
    )
    op.create_index("ix_incidents_host", "incidents", ["host"])
    op.create_index("ix_incidents_last_flag_at", "incidents", ["last_flag_at"])
    op.create_index("uq_incidents_open_host", "incidents", ["host"], unique=True, postgresql_where=sa.text("status = 'open'"))

    op.add_column("judge_results", sa.Column("incident_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("judge_results", sa.Column("incident_event", sa.String(), nullable=True))
    op.create_foreign_key("fk_judge_results_incident", "judge_results", "incidents", ["incident_id"], ["id"])
    op.create_index("ix_judge_results_incident_id", "judge_results", ["incident_id"])
    op.create_check_constraint(
        "ck_judge_results_incident_event",
        "judge_results",
        "incident_event IS NULL OR incident_event IN ('opened', 'escalated', 'repeat')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_judge_results_incident_event", "judge_results")
    op.drop_index("ix_judge_results_incident_id", "judge_results")
    op.drop_constraint("fk_judge_results_incident", "judge_results")
    op.drop_column("judge_results", "incident_event")
    op.drop_column("judge_results", "incident_id")
    op.drop_table("incidents")
