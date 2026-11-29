"""Add server defaults to email verification token timestamps.

Revision ID: d7e4a9b2c631
Revises: c4e8a1b7d902
"""

import sqlalchemy as sa

from alembic import op

revision = "d7e4a9b2c631"
down_revision = "c4e8a1b7d902"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "email_verification_tokens",
        "created_at",
        existing_type=sa.DateTime(timezone=True),
        existing_nullable=False,
        server_default=sa.func.now(),
    )

    op.alter_column(
        "email_verification_tokens",
        "updated_at",
        existing_type=sa.DateTime(timezone=True),
        existing_nullable=False,
        server_default=sa.func.now(),
    )


def downgrade() -> None:
    op.alter_column(
        "email_verification_tokens",
        "updated_at",
        existing_type=sa.DateTime(timezone=True),
        existing_nullable=False,
        server_default=None,
    )

    op.alter_column(
        "email_verification_tokens",
        "created_at",
        existing_type=sa.DateTime(timezone=True),
        existing_nullable=False,
        server_default=None,
    )
