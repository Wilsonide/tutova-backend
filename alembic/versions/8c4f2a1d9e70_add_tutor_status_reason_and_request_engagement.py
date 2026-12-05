"""add tutor account status reasons and general request engagement lock

Revision ID: 8c4f2a1d9e70
Revises: 6d3f9a2c1b80
Create Date: 2026-12-04
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "8c4f2a1d9e70"
down_revision: Union[str, None] = "6d3f9a2c1b80"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("status_reason", sa.String(length=1000), nullable=True),
    )
    op.add_column(
        "tutoring_requests",
        sa.Column(
            "is_general_request",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
    )
    # Existing requests with a selected tutor are treated as direct requests;
    # new broadcast requests explicitly persist this distinction at creation.
    op.execute(
        "UPDATE tutoring_requests SET is_general_request = false "
        "WHERE selected_tutor_id IS NOT NULL"
    )
    op.add_column(
        "tutoring_requests",
        sa.Column("engaged_tutor_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "tutoring_requests",
        sa.Column("engaged_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_tutoring_requests_engaged_tutor_id",
        "tutoring_requests",
        "tutor_profiles",
        ["engaged_tutor_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_tutoring_requests_engaged_tutor_id",
        "tutoring_requests",
        ["engaged_tutor_id"],
    )
    op.alter_column("tutoring_requests", "is_general_request", server_default=None)


def downgrade() -> None:
    op.drop_index(
        "ix_tutoring_requests_engaged_tutor_id",
        table_name="tutoring_requests",
    )
    op.drop_constraint(
        "fk_tutoring_requests_engaged_tutor_id",
        "tutoring_requests",
        type_="foreignkey",
    )
    op.drop_column("tutoring_requests", "engaged_at")
    op.drop_column("tutoring_requests", "engaged_tutor_id")
    op.drop_column("tutoring_requests", "is_general_request")
    op.drop_column("users", "status_reason")
