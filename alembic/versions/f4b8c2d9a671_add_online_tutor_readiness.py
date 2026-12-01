"""Add online teaching equipment and resource declarations.

Revision ID: f4b8c2d9a671
Revises: e9c7b2a41d63
Create Date: 2026-12-01
"""
from alembic import op
import sqlalchemy as sa

revision = "f4b8c2d9a671"
down_revision = "e9c7b2a41d63"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tutor_profiles", sa.Column("has_pc_for_online_teaching", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("tutor_profiles", sa.Column("provides_online_teaching_resources", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("tutor_profiles", "provides_online_teaching_resources")
    op.drop_column("tutor_profiles", "has_pc_for_online_teaching")
