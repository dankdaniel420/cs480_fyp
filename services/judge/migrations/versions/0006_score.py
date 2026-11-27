"""record the decision score on verdicts

The suggestion engine (SCRUM-194) needs the threshold-comparable input the
judge used, not just the derived confidence. New verdicts store their score;
older rows keep NULL, which the engine treats as insufficient evidence rather
than guessing.

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("judge_results", sa.Column("score", sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column("judge_results", "score")
