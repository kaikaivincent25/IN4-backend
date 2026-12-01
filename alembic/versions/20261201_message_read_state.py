"""Add read state to conversation messages.

Revision ID: 20261201_message_read
Revises: 20261201_account_security
Create Date: 2026-12-01
"""

from alembic import op
import sqlalchemy as sa


revision = "20261201_message_read"
down_revision = "20261201_account_security"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "community_conversationmessage",
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("community_conversationmessage", "read_at")
