"""Add email verification state to user accounts.

Revision ID: 20261201_account_security
Revises: 20261104_expert_payment
Create Date: 2026-12-01
"""

from alembic import op
import sqlalchemy as sa


revision = "20261201_account_security"
down_revision = "20261104_expert_payment"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users_customuser",
        sa.Column("is_email_verified", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column(
        "users_customuser",
        sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("users_customuser", "email_verified_at")
    op.drop_column("users_customuser", "is_email_verified")
