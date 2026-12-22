"""Database diagnostics that cannot create or change a database."""

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app import __version__
from app.config import Settings, validate_runtime_settings
from app.control_models import Congregation, CongregationStatus
from app.models import GenerationRun, Person, Territory
from app.services.generator_integration import generator_readiness, latest_completed_run
from app.tenancy import decrypt_database_url


@contextmanager
def readonly_connection(database_url: str):
    url = make_url(database_url)
    if url.get_backend_name() == "sqlite":
        if not url.database or url.database == ":memory:" or url.query:
            raise ValueError("La diagnostica SQLite richiede un file locale")
        uri = Path(url.database).resolve().as_uri() + "?mode=ro"
        engine = create_engine("sqlite+pysqlite://", creator=lambda: sqlite3.connect(uri, uri=True))
    else:
        engine = create_engine(url, connect_args={"connect_timeout": 5})
    try:
        with engine.connect() as connection:
            if connection.dialect.name == "postgresql":
                connection.execute(text("SET TRANSACTION READ ONLY"))
            yield connection
    finally:
        engine.dispose()


def diagnose(settings: Settings, slug: str | None = None) -> dict:
    validate_runtime_settings(settings)
    report = {
        "status": "ok",
        "version": __version__,
        "environment": settings.environment,
        "multi_tenant_enabled": settings.multi_tenant_enabled,
    }
    data_root = settings.data_root
    database_url = settings.database_url
    if settings.multi_tenant_enabled:
        with readonly_connection(settings.control_database_url) as connection, Session(connection) as control:
            if slug is None:
                rows = control.execute(
                    select(Congregation.slug, Congregation.status).order_by(Congregation.slug)
                ).all()
                return {
                    **report, "scope": "global", "control_database": "ok",
                    "congregations": [{"slug": row.slug, "status": row.status.value} for row in rows],
                }
            row = control.scalar(select(Congregation).where(Congregation.slug == slug.strip().casefold()))
            if row is None or row.status != CongregationStatus.active:
                raise ValueError("Congregazione non disponibile")
            database_url = decrypt_database_url(row.encrypted_database_url)
            data_root /= Path("congregations") / row.data_root_name
            slug = row.slug

    with readonly_connection(database_url) as connection, Session(connection) as db:
        tables = set(inspect(connection).get_table_names())
        revision = db.scalar(text("SELECT version_num FROM alembic_version")) if "alembic_version" in tables else None
        latest = latest_completed_run(db) if GenerationRun.__tablename__ in tables else None
        return {
            **report, "scope": "local", "database": "ok", "database_revision": revision,
            "data_root": str(data_root.resolve()),
            "data_root_writable": data_root.is_dir() and os.access(data_root, os.W_OK),
            "territories": db.query(Territory).count(),
            "people": db.query(Person).count(),
            "generator": generator_readiness(settings, tenant_slug=slug),
            "latest_generation_run_id": latest.id if latest else None,
        }
