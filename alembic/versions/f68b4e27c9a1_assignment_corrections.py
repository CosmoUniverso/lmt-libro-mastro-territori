"""Preserve canceled assignments and release their copies.

Revision ID: f68b4e27c9a1
Revises: a6d1039c7e21
"""

from alembic import op
import sqlalchemy as sa

revision = "f68b4e27c9a1"
down_revision = "a6d1039c7e21"
branch_labels = None
depends_on = None


def _copy_index(predicate):
    op.create_index(
        "uq_open_assignment_per_copy", "assignment_copies", ["copy_id"], unique=True,
        postgresql_where=sa.text(predicate), sqlite_where=sa.text(predicate),
    )


def upgrade():
    op.add_column("assignments", sa.Column("canceled_at", sa.DateTime(timezone=True)))
    op.add_column("assignment_copies", sa.Column("voided_at", sa.DateTime(timezone=True)))
    op.add_column("tags", sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False))
    op.drop_index("uq_open_assignment_per_copy", table_name="assignment_copies")
    _copy_index("returned_at IS NULL AND voided_at IS NULL")


def downgrade():
    database = op.get_bind()
    if database.execute(sa.text("SELECT COUNT(*) FROM assignment_copies WHERE voided_at IS NOT NULL")).scalar():
        raise RuntimeError("Downgrade bloccato: sono presenti copie annullate o corrette.")
    if database.execute(sa.text("SELECT COUNT(*) FROM assignments WHERE canceled_at IS NOT NULL")).scalar():
        raise RuntimeError("Downgrade bloccato: sono presenti assegnazioni annullate.")
    if database.execute(sa.text("SELECT COUNT(*) FROM tags WHERE NOT is_active")).scalar():
        raise RuntimeError("Downgrade bloccato: sono presenti tag archiviati.")
    op.drop_index("uq_open_assignment_per_copy", table_name="assignment_copies")
    op.drop_column("assignment_copies", "voided_at")
    op.drop_column("assignments", "canceled_at")
    op.drop_column("tags", "is_active")
    _copy_index("returned_at IS NULL")
