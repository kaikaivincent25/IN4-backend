"""Add expert availability and consultation requests.

Revision ID: 20261201_expert_scheduling
Revises: 20261201_topic_preferences
Create Date: 2026-12-01
"""

from alembic import op
import sqlalchemy as sa


revision = "20261201_expert_scheduling"
down_revision = "20261201_topic_preferences"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "experts_availability",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("expert_id", sa.Integer(), sa.ForeignKey("experts_expert.id", ondelete="CASCADE"), nullable=False),
        sa.Column("weekday", sa.Integer(), nullable=False),
        sa.Column("start_time", sa.String(length=5), nullable=False),
        sa.Column("end_time", sa.String(length=5), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=False, server_default="30"),
        sa.Column("timezone", sa.String(length=64), nullable=False, server_default="Africa/Nairobi"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_experts_availability_expert_id", "experts_availability", ["expert_id"])

    op.create_table(
        "experts_consultationrequest",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("expert_id", sa.Integer(), sa.ForeignKey("experts_expert.id", ondelete="CASCADE"), nullable=False),
        sa.Column("requester_id", sa.Integer(), sa.ForeignKey("users_customuser.id", ondelete="CASCADE"), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=False, server_default="30"),
        sa.Column("consultation_method", sa.String(length=80), nullable=False),
        sa.Column("topic", sa.String(length=200), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("expert_note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_experts_consultationrequest_expert_id", "experts_consultationrequest", ["expert_id"])
    op.create_index("ix_experts_consultationrequest_requester_id", "experts_consultationrequest", ["requester_id"])
    op.create_index("ix_experts_consultationrequest_status", "experts_consultationrequest", ["status"])


def downgrade() -> None:
    op.drop_index("ix_experts_consultationrequest_status", table_name="experts_consultationrequest")
    op.drop_index("ix_experts_consultationrequest_requester_id", table_name="experts_consultationrequest")
    op.drop_index("ix_experts_consultationrequest_expert_id", table_name="experts_consultationrequest")
    op.drop_table("experts_consultationrequest")
    op.drop_index("ix_experts_availability_expert_id", table_name="experts_availability")
    op.drop_table("experts_availability")
