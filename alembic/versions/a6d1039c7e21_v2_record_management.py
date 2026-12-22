"""Gestione modifiche e cancellazioni del registro V2.

Revision ID: a6d1039c7e21
Revises: df172e29a101
"""
from alembic import op
import sqlalchemy as sa

revision = "a6d1039c7e21"
down_revision = "df172e29a101"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("legacy_v2_imported_rows", sa.Column("manually_edited", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table("legacy_v2_suppressed_rows",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("source_system", sa.String(80), nullable=False),
        sa.Column("source_row_id", sa.String(36), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.UniqueConstraint("source_system", "source_row_id", name="uq_legacy_v2_suppressed_source"))

def downgrade():
    connection = op.get_bind()
    if connection.execute(sa.text("SELECT COUNT(*) FROM legacy_v2_suppressed_rows")).scalar():
        raise RuntimeError("Downgrade bloccato: sono presenti eliminazioni V2 registrate")
    if connection.execute(sa.text("SELECT COUNT(*) FROM legacy_v2_imported_rows WHERE manually_edited = 1")).scalar():
        raise RuntimeError("Downgrade bloccato: sono presenti modifiche manuali V2")
    op.drop_table("legacy_v2_suppressed_rows")
    op.drop_column("legacy_v2_imported_rows", "manually_edited")
