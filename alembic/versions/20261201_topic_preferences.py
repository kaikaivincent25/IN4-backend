"""Add user topic preferences for personalised recommendations.

Revision ID: 20261201_topic_preferences
Revises: 20261201_message_read
Create Date: 2026-12-01
"""

from alembic import op
import sqlalchemy as sa


revision = "20261201_topic_preferences"
down_revision = "20261201_message_read"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users_customuser",
        sa.Column("topic_preferences", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
    )


def downgrade() -> None:
    op.drop_column("users_customuser", "topic_preferences")
