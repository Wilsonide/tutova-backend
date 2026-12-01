"""store structured online meeting links in monthly progress logs

Revision ID: f8c1d7a2b940
Revises: f4b8c2d9a671
Create Date: 2026-12-01
"""
from alembic import op
import sqlalchemy as sa

revision = "f8c1d7a2b940"
down_revision = "f4b8c2d9a671"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "progress_log_entries",
        sa.Column("meeting_link", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("progress_log_entries", "meeting_link")
