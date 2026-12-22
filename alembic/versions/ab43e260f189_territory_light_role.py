"""Install the restricted territory desk role in an existing congregation."""
from uuid import uuid4

from alembic import op
from sqlalchemy import column, select, table

revision = "ab43e260f189"
down_revision = "d8613dbac650"
branch_labels = None
depends_on = None


def upgrade():
    roles = table("roles", column("id"), column("name"), column("description"))
    connection = op.get_bind()
    if not connection.scalar(select(roles.c.id).where(roles.c.name == "territory_light")):
        connection.execute(roles.insert().values(id=str(uuid4()), name="territory_light",
                                                description="Reparto Territori · consegna e rientro"))


def downgrade():
    raise RuntimeError("Downgrade bloccato: il ritorno a una release senza territory_light richiede il ripristino amministrativo del backup")
