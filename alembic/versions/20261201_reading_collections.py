"""Add named reading collections and article reading progress.

Revision ID: 20261201_reading_collections
Revises: 20261201_expert_scheduling
Create Date: 2026-12-01
"""

from alembic import op
import sqlalchemy as sa


revision = "20261201_reading_collections"
down_revision = "20261201_expert_scheduling"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "engagements_readingcollection",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users_customuser.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_engagements_readingcollection_user_id", "engagements_readingcollection", ["user_id"])

    op.create_table(
        "engagements_readingcollectionitem",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("collection_id", sa.Integer(), sa.ForeignKey("engagements_readingcollection.id", ondelete="CASCADE"), nullable=False),
        sa.Column("article_id", sa.Integer(), sa.ForeignKey("articles_article.id", ondelete="CASCADE"), nullable=False),
        sa.Column("added_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("collection_id", "article_id", name="uq_collection_article"),
    )
    op.create_index("ix_engagements_readingcollectionitem_collection_id", "engagements_readingcollectionitem", ["collection_id"])
    op.create_index("ix_engagements_readingcollectionitem_article_id", "engagements_readingcollectionitem", ["article_id"])

    op.create_table(
        "engagements_articlereadingprogress",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users_customuser.id", ondelete="CASCADE"), nullable=False),
        sa.Column("article_id", sa.Integer(), sa.ForeignKey("articles_article.id", ondelete="CASCADE"), nullable=False),
        sa.Column("progress_percent", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("completed", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("user_id", "article_id", name="uq_reading_progress"),
    )
    op.create_index("ix_engagements_articlereadingprogress_user_id", "engagements_articlereadingprogress", ["user_id"])
    op.create_index("ix_engagements_articlereadingprogress_article_id", "engagements_articlereadingprogress", ["article_id"])


def downgrade() -> None:
    op.drop_index("ix_engagements_articlereadingprogress_article_id", table_name="engagements_articlereadingprogress")
    op.drop_index("ix_engagements_articlereadingprogress_user_id", table_name="engagements_articlereadingprogress")
    op.drop_table("engagements_articlereadingprogress")
    op.drop_index("ix_engagements_readingcollectionitem_article_id", table_name="engagements_readingcollectionitem")
    op.drop_index("ix_engagements_readingcollectionitem_collection_id", table_name="engagements_readingcollectionitem")
    op.drop_table("engagements_readingcollectionitem")
    op.drop_index("ix_engagements_readingcollection_user_id", table_name="engagements_readingcollection")
    op.drop_table("engagements_readingcollection")
