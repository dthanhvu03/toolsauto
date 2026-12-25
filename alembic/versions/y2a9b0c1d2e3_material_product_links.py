"""viral_materials: món bán kèm video (giỏ hàng TikTok gốc) và link hoa hồng TikTok + Shopee.

Revision ID: y2a9b0c1d2e3
Revises: x1f8a9b0c1d2
Create Date: 2026-12-25
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "y2a9b0c1d2e3"
down_revision = "x1f8a9b0c1d2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("viral_materials", sa.Column("product_info", sa.Text(), nullable=True))
    op.add_column("viral_materials", sa.Column("product_next_at", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("viral_materials", "product_next_at")
    op.drop_column("viral_materials", "product_info")
