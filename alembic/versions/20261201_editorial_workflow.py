"""Add assignment state to article revision reviews.

Revision ID: 20261201_editorial_workflow
Revises: 20261201_reading_collections
Create Date: 2026-12-01
"""

from alembic import op
import sqlalchemy as sa


revision = "20261201_editorial_workflow"
down_revision = "20261201_reading_collections"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("articles_articlerevision", sa.Column("assigned_reviewer_id", sa.Integer(), nullable=True))
    op.add_column("articles_articlerevision", sa.Column("assigned_at", sa.DateTime(timezone=True), nullable=True))
    op.create_foreign_key(
        "fk_articles_articlerevision_assigned_reviewer",
        "articles_articlerevision",
        "users_customuser",
        ["assigned_reviewer_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_articles_articlerevision_assigned_reviewer_id",
        "articles_articlerevision",
        ["assigned_reviewer_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_articles_articlerevision_assigned_reviewer_id",
        table_name="articles_articlerevision",
    )
    op.drop_constraint(
        "fk_articles_articlerevision_assigned_reviewer",
        "articles_articlerevision",
        type_="foreignkey",
    )
    op.drop_column("articles_articlerevision", "assigned_at")
    op.drop_column("articles_articlerevision", "assigned_reviewer_id")
