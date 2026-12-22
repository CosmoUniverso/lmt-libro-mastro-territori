from datetime import datetime
from uuid import uuid4

from sqlalchemy import JSON, DateTime, Index, Integer, String, event
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class SyncState(Base):
    __tablename__ = "sync_state"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    generation: Mapped[str] = mapped_column(String(36), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)


class QueuedOperation(Base):
    __tablename__ = "queued_operations"
    __table_args__ = (
        Index("ix_queued_operation_fifo", "status", "sequence"),
        Index("ix_queued_operation_actor", "actor_id", "sequence"),
        Index("ix_queued_operation_actor_rate", "actor_id", "received_at"),
    )

    sequence: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    operation_id: Mapped[str] = mapped_column(String(36), unique=True, nullable=False)
    actor_id: Mapped[str] = mapped_column(String(36), nullable=False)
    generation: Mapped[str] = mapped_column(String(36), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(36), nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    parameters: Mapped[dict] = mapped_column(JSON, nullable=False)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    available_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result: Mapped[dict | None] = mapped_column(JSON)
    error_code: Mapped[str | None] = mapped_column(String(48))
    message: Mapped[str | None] = mapped_column(String(300))


REVISION_TABLES = (
    "people", "territory_zones", "territories", "territory_copies", "territory_addresses",
    "territory_assets", "assignments", "assignment_copies", "campaigns", "tags",
    "operator_layouts", "tenant_configuration", "users", "user_roles",
)


def install_sync_state(connection):
    connection.execute(SyncState.__table__.insert().values(id=1, generation=str(uuid4()), revision=0))
    if connection.dialect.name == "postgresql":
        connection.exec_driver_sql(
            "CREATE OR REPLACE FUNCTION lmt_change_revision() RETURNS trigger LANGUAGE plpgsql AS $$ "
            "BEGIN UPDATE sync_state SET revision = revision + 1 WHERE id = 1; RETURN NULL; END $$"
        )
        for table in REVISION_TABLES:
            connection.exec_driver_sql(
                f"CREATE TRIGGER lmt_change_revision AFTER INSERT OR UPDATE OR DELETE ON {table} "
                "FOR EACH STATEMENT EXECUTE FUNCTION lmt_change_revision()"
            )
    else:
        for table in REVISION_TABLES:
            for action in ("INSERT", "UPDATE", "DELETE"):
                connection.exec_driver_sql(
                    f"CREATE TRIGGER lmt_revision_{table}_{action.lower()} AFTER {action} ON {table} "
                    "BEGIN UPDATE sync_state SET revision = revision + 1 WHERE id = 1; END"
                )


@event.listens_for(Base.metadata, "after_create")
def _create_sync_state(metadata, connection, tables, **kwargs):
    if SyncState.__table__ in tables:
        install_sync_state(connection)
