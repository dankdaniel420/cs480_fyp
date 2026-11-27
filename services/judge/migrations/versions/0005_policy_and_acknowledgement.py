"""versioned judge policy, verdict acknowledgement

`judge_policy` is append-only (a trigger refuses UPDATE and DELETE). Each verdict
records the policy version it was judged under, and who acknowledged it.
Existing verdicts keep policy_version NULL: they predate policies.

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "judge_policy",
        sa.Column("version", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("policy", postgresql.JSONB(), nullable=False),
        sa.Column("changed_by", sa.String(), nullable=True),
        sa.Column("changed_by_name", sa.String(), nullable=False),
        sa.Column("reason", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("version"),
    )
    op.execute(
        """
        CREATE FUNCTION judge_policy_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          RAISE EXCEPTION 'judge_policy is append-only';
        END $$
        """
    )
    op.execute(
        "CREATE TRIGGER judge_policy_append_only BEFORE UPDATE OR DELETE ON judge_policy "
        "FOR EACH ROW EXECUTE FUNCTION judge_policy_append_only()"
    )

    op.add_column("judge_results", sa.Column("policy_version", sa.Integer(), nullable=True))
    op.add_column("judge_results", sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("judge_results", sa.Column("acknowledged_by", sa.String(), nullable=True))
    op.add_column("judge_results", sa.Column("acknowledged_by_name", sa.String(), nullable=True))
    op.add_column("judge_results", sa.Column("acknowledgement_note", sa.String(length=500), nullable=True))
    op.create_foreign_key("fk_judge_results_policy_version", "judge_results", "judge_policy", ["policy_version"], ["version"])
    op.create_check_constraint("ck_ack_complete", "judge_results", "(acknowledged_at IS NULL) = (acknowledged_by IS NULL)")
    op.create_index(
        "ix_judge_results_open",
        "judge_results",
        [sa.text("created_at DESC")],
        postgresql_where=sa.text("acknowledged_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_judge_results_open", table_name="judge_results")
    op.drop_constraint("ck_ack_complete", "judge_results", type_="check")
    op.drop_constraint("fk_judge_results_policy_version", "judge_results", type_="foreignkey")
    for column in ("acknowledgement_note", "acknowledged_by_name", "acknowledged_by", "acknowledged_at", "policy_version"):
        op.drop_column("judge_results", column)
    op.execute("DROP TRIGGER judge_policy_append_only ON judge_policy")
    op.execute("DROP FUNCTION judge_policy_append_only()")
    op.drop_table("judge_policy")
