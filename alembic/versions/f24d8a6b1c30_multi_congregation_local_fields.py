"""campi locali per autenticazione multi-congregazione

Revision ID: f24d8a6b1c30
Revises: b91f4c2d8e10
Create Date: 2026-07-27
"""
from alembic import op
import sqlalchemy as sa

revision = "f24d8a6b1c30"
down_revision = "b91f4c2d8e10"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("must_change_password", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch.add_column(sa.Column("temporary_password_expires_at", sa.DateTime(timezone=True), nullable=True))


def downgrade():
    with op.batch_alter_table("users") as batch:
        batch.drop_column("temporary_password_expires_at")
        batch.drop_column("must_change_password")
