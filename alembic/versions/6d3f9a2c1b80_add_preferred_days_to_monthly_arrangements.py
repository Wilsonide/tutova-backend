"""store parent-selected recurring lesson days on monthly arrangements

Revision ID: 6d3f9a2c1b80
Revises: f8c1d7a2b940
Create Date: 2026-12-01
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "6d3f9a2c1b80"
down_revision: Union[str, None] = "f8c1d7a2b940"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "monthly_tutoring_arrangements",
        sa.Column(
            "preferred_lesson_days",
            sa.JSON(),
            nullable=False,
            server_default=sa.text("'[]'"),
        ),
    )
    op.add_column(
        "monthly_tutoring_arrangements",
        sa.Column("meet_greet_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("monthly_tutoring_arrangements", "meet_greet_at")
    op.drop_column("monthly_tutoring_arrangements", "preferred_lesson_days")
