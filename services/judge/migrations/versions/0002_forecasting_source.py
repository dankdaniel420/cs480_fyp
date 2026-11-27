"""forecasting as a verdict source

Revision ID: 0002
Revises: 0001
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

CONSTRAINT = "ck_judge_results_source_service"


def upgrade() -> None:
    op.drop_constraint(CONSTRAINT, "judge_results", type_="check")
    op.create_check_constraint(CONSTRAINT, "judge_results", "source_service IN ('detection', 'prediction', 'forecasting')")


def downgrade() -> None:
    # Fails while forecasting verdicts exist, rather than silently deleting them.
    op.drop_constraint(CONSTRAINT, "judge_results", type_="check")
    op.create_check_constraint(CONSTRAINT, "judge_results", "source_service IN ('detection', 'prediction')")
