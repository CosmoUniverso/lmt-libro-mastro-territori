from collections.abc import Generator

from fastapi import HTTPException, Request
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app import TENANT_SCHEMA_REVISION
from app.config import get_settings


class Base(DeclarativeBase):
    pass


settings = get_settings()
connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
engine = create_engine(settings.database_url, future=True, pool_pre_ping=True, connect_args=connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, class_=Session)


def get_db(request: Request) -> Generator[Session, None, None]:
    if (settings.multi_tenant_enabled and not request.url.path.startswith("/api/")
            and request.session.get("password_change_required")):
        allowed = {"/account/change-required-password", "/logout"}
        if request.url.path not in allowed:
            raise HTTPException(status_code=307, headers={"Location": "/account/change-required-password"})
    if not settings.multi_tenant_enabled:
        with SessionLocal() as db:
            yield db
        return

    from app.tenancy import resolve_request_congregation, tenant_registry

    congregation = resolve_request_congregation(request)
    if not congregation:
        if request.method == "GET" and request.url.path == "/dashboard":
            raise HTTPException(status_code=303, headers={"Location": "/login"})
        raise HTTPException(status_code=409, detail={"code": "congregation_required", "message": "Congregazione non selezionata"})
    if congregation.schema_version != TENANT_SCHEMA_REVISION:
        raise HTTPException(status_code=503, detail={"code": "catalogue_migration_pending",
                            "message": "Catalogo sospeso fino alla verifica e migrazione RC8"})
    with tenant_registry.session(congregation.id) as db:
        request.state.congregation = congregation
        db.info["congregation_id"] = congregation.id
        db.info["congregation_slug"] = congregation.slug
        yield db


def create_schema(bind=None) -> None:
    from app import models  # noqa: F401

    Base.metadata.create_all(bind=bind or engine)
