"""Tracciamento importazioni V2 senza alterare assegnazioni esistenti.

Revision ID: df172e29a101
Revises: e209b1d6a151
"""
from alembic import op
import sqlalchemy as sa

revision = "df172e29a101"
down_revision = "e209b1d6a151"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "legacy_v2_imported_rows",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("source_system", sa.String(80), nullable=False),
        sa.Column("source_row_id", sa.String(36), nullable=False),
        sa.Column("source_fingerprint", sa.String(64), nullable=False),
        sa.Column("source_baseline_sha256", sa.String(64), nullable=False),
        sa.Column("source_copy_kind", sa.String(12), nullable=False),
        sa.Column("assignment_id", sa.String(36), sa.ForeignKey("assignments.id", ondelete="RESTRICT"), nullable=False, unique=True),
        sa.Column("imported_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("source_system", "source_row_id", name="uq_legacy_v2_source_row"),
    )


def downgrade():
    # Non cancellare lo storico di importazione se sono presenti assegnazioni tracciate.
    conn = op.get_bind()
    count = conn.execute(sa.text("SELECT COUNT(*) FROM legacy_v2_imported_rows")).scalar()
    if count:
        raise RuntimeError("Impossibile eseguire downgrade: sono presenti importazioni V2 tracciate")
    op.drop_table("legacy_v2_imported_rows")
