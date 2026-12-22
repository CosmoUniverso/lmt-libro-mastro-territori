"""Permit specifically authorized operators to manage people and movements."""

from alembic import op
from sqlalchemy import Boolean, Column, false

revision = "a580ff193a3b"
down_revision = "f68b4e27c9a1"
branch_labels = None
depends_on = None


def upgrade():
    for name in ("can_manage_movements", "can_manage_people"):
        op.add_column("users", Column(name, Boolean(), nullable=False, server_default=false()))


def downgrade():
    with op.batch_alter_table("users") as batch:
        batch.drop_column("can_manage_people")
        batch.drop_column("can_manage_movements")
