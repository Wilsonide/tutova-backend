"""Add referee honorific and onboarding reminder tracking.

Revision ID: e9c7b2a41d63
Revises: c6f2a9d1e840, d7e4a9b2c631, 0c91e7b4a632
Create Date: 2026-12-01
"""
from alembic import op
import sqlalchemy as sa

revision = "e9c7b2a41d63"
down_revision = ("c6f2a9d1e840", "d7e4a9b2c631", "0c91e7b4a632")
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "tutor_referees",
        sa.Column("title", sa.String(length=40), nullable=False, server_default="Mr/Ms"),
    )
    op.create_table(
        "tutor_onboarding_reminders",
        sa.Column("tutor_user_id", sa.Uuid(), nullable=False),
        sa.Column("reminder_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["tutor_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tutor_user_id"),
    )
    op.add_column(
        "progress_log_entries",
        sa.Column("monthly_arrangement_id", sa.Uuid(), nullable=True),
    )
    op.create_index(
        "ix_progress_log_entries_monthly_arrangement_id",
        "progress_log_entries",
        ["monthly_arrangement_id"],
    )
    op.create_foreign_key(
        "fk_progress_log_entries_monthly_arrangement_id",
        "progress_log_entries",
        "monthly_tutoring_arrangements",
        ["monthly_arrangement_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_tutor_onboarding_reminders_tutor_user_id",
        "tutor_onboarding_reminders",
        ["tutor_user_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_tutor_onboarding_reminders_tutor_user_id", table_name="tutor_onboarding_reminders")
    op.drop_table("tutor_onboarding_reminders")
    op.drop_constraint("fk_progress_log_entries_monthly_arrangement_id", "progress_log_entries", type_="foreignkey")
    op.drop_index("ix_progress_log_entries_monthly_arrangement_id", table_name="progress_log_entries")
    op.drop_column("progress_log_entries", "monthly_arrangement_id")
    op.drop_column("tutor_referees", "title")
