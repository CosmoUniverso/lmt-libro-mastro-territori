"""Persist operations and committed revisions."""
from alembic import op

from app import models  # noqa: F401
from app.operation_models import QueuedOperation, REVISION_TABLES, SyncState, install_sync_state


revision = "f1c890ac2e71"
down_revision = "ab43e260f189"
branch_labels = None
depends_on = None


def upgrade():
    connection = op.get_bind()
    SyncState.__table__.create(connection)
    QueuedOperation.__table__.create(connection)
    install_sync_state(connection)


def downgrade():
    connection = op.get_bind()
    if connection.exec_driver_sql("SELECT 1 FROM queued_operations LIMIT 1").first():
        raise RuntimeError("Coda RC8 presente: esportare e riconciliare prima del downgrade")
    if connection.dialect.name == "postgresql":
        for table in REVISION_TABLES:
            connection.exec_driver_sql(f"DROP TRIGGER lmt_change_revision ON {table}")
        connection.exec_driver_sql("DROP FUNCTION lmt_change_revision()")
    else:
        for table in REVISION_TABLES:
            for action in ("insert", "update", "delete"):
                connection.exec_driver_sql(f"DROP TRIGGER lmt_revision_{table}_{action}")
    QueuedOperation.__table__.drop(connection)
    SyncState.__table__.drop(connection)
