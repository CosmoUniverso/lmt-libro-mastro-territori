"""Use one open movement per territory and store role layouts."""

from alembic import op
from sqlalchemy import JSON, Column, String, text

from app.services.movement_integrity import legacy_conflicts

revision = "d8613dbac650"
down_revision = "a580ff193a3b"
branch_labels = None
depends_on = None


def upgrade():
    connection = op.get_bind()
    if connection.dialect.name == "postgresql":
        connection.execute(text("LOCK TABLE assignments IN SHARE ROW EXCLUSIVE MODE"))
    else:
        connection.execute(text("UPDATE assignments SET id = id WHERE 1 = 0"))
    conflicts = legacy_conflicts(connection)
    if conflicts:
        summary = "\n".join(f"{book.value} n. {number}: {left} / {right}"
                            for book, number, left, right in conflicts)
        raise RuntimeError(f"Catalogo bloccato: {len(conflicts)} coppie di movimenti sovrapposti. "
                           f"Riconciliazione autorizzata richiesta.\n{summary}")
    where = text("status = 'open'")
    op.create_index("uq_open_assignment_per_territory", "assignments", ["territory_id"],
                    unique=True, postgresql_where=where, sqlite_where=where)
    op.create_table("operator_layouts", Column("role", String(40), primary_key=True),
                    Column("configuration", JSON(), nullable=False))


def downgrade():
    op.drop_table("operator_layouts")
    op.drop_index("uq_open_assignment_per_territory", table_name="assignments")
