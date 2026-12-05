"""add explicit business payout activation configuration

Revision ID: b7e2c9a41f60
Revises: 8c4f2a1d9e70
"""
from typing import Sequence, Union
import sqlalchemy as sa
from alembic import op

revision: str = "b7e2c9a41f60"
down_revision: Union[str, None] = "8c4f2a1d9e70"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "business_payout_configuration",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("business_legal_name", sa.String(180), nullable=False, server_default="Tutova Learning Ltd"),
        sa.Column("registered_business_confirmed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("transfers_enabled_confirmed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("settlement_account_confirmed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("webhook_configured_confirmed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("payouts_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("enabled_by_user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("enabled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.execute("INSERT INTO business_payout_configuration (id, business_legal_name) VALUES (1, 'Tutova Learning Ltd')")


def downgrade() -> None:
    op.drop_table("business_payout_configuration")
