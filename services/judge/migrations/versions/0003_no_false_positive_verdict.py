"""no automatic false positive verdict

The judge no longer calls anything a false positive; that is for the user to
decide. Verdicts it already filed as false positives become inconclusive, which
is what the current rule gives any score below the confirm threshold. Nothing
is deleted.

Revision ID: 0003
Revises: 0002
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

CONSTRAINT = "ck_judge_results_verdict"


def upgrade() -> None:
    op.drop_constraint(CONSTRAINT, "judge_results", type_="check")
    op.execute("UPDATE judge_results SET verdict = 'inconclusive' WHERE verdict = 'false_positive'")
    op.create_check_constraint(CONSTRAINT, "judge_results", "verdict IN ('confirmed', 'inconclusive')")


def downgrade() -> None:
    # Which inconclusive verdicts were once false positives isn't recorded, so they stay inconclusive.
    op.drop_constraint(CONSTRAINT, "judge_results", type_="check")
    op.create_check_constraint(CONSTRAINT, "judge_results", "verdict IN ('confirmed', 'inconclusive', 'false_positive')")
