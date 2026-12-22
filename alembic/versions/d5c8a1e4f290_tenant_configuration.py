"""configurazione locale della congregazione

Revision ID: d5c8a1e4f290
Revises: f24d8a6b1c30
Create Date: 2026-07-27
"""
from alembic import op
import sqlalchemy as sa

revision = "d5c8a1e4f290"
down_revision = "f24d8a6b1c30"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "tenant_configuration",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("my_maps_general_url", sa.String(length=1000), nullable=True),
        sa.Column("my_maps_commercial_url", sa.String(length=1000), nullable=True),
        sa.Column("overdue_months", sa.Integer(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_by_user_id", sa.String(length=36), nullable=True),
        sa.ForeignKeyConstraint(["updated_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade():
    op.drop_table("tenant_configuration")
