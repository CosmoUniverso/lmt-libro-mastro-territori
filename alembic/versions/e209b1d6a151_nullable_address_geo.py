"""Coordinates optional when importing a paper territory ledger.

Revision ID: e209b1d6a151
Revises: d5c8a1e4f290
"""
from alembic import op
import sqlalchemy as sa

revision = "e209b1d6a151"
down_revision = "d5c8a1e4f290"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("territory_addresses") as batch:
        batch.alter_column("latitude", existing_type=sa.Float, nullable=True)
        batch.alter_column("longitude", existing_type=sa.Float, nullable=True)


def downgrade():
    # Evitiamo falsificazioni: la migrazione inversa non può inventare coordinate mancanti.
    bind = op.get_bind()
    unknowns = bind.execute(sa.text(
        "SELECT COUNT(*) FROM territory_addresses WHERE latitude IS NULL OR longitude IS NULL"
    )).scalar()
    if unknowns:
        raise RuntimeError("Rollback non sicuro: esistono indirizzi senza coordinate")
    with op.batch_alter_table("territory_addresses") as batch:
        batch.alter_column("latitude", existing_type=sa.Float, nullable=False)
        batch.alter_column("longitude", existing_type=sa.Float, nullable=False)
