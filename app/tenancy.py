from __future__ import annotations

import base64
import hashlib
import re
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator
from urllib.parse import quote_plus

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException, Request
from sqlalchemy import create_engine, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.control_db import ControlSessionLocal
from app.control_models import Congregation, CongregationStatus
from app.tenant_context import reset_tenant_context, set_tenant_context

_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def normalize_slug(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.strip().casefold()).strip("-")
    if not slug or len(slug) > 60 or not _SLUG_RE.fullmatch(slug):
        raise ValueError("Codice congregazione non valido")
    return slug


def _fernet() -> Fernet:
    settings = get_settings()
    # Chiave separata dalle sessioni: la rotazione di SECRET_KEY non rende
    # indecifrabili le credenziali dei database congregazione.
    material = settings.tenant_credential_key or settings.secret_key
    digest = hashlib.sha256(material.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_database_url(url: str) -> str:
    return _fernet().encrypt(url.encode("utf-8")).decode("ascii")


def decrypt_database_url(value: str) -> str:
    try:
        return _fernet().decrypt(value.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise RuntimeError("Credenziali database congregazione non decifrabili") from exc


def build_tenant_database_url(*, slug: str, db_name: str, db_user: str, db_password: str) -> str:
    settings = get_settings()
    if settings.tenant_database_backend == "sqlite":
        root = settings.data_root / "congregations" / slug
        root.mkdir(parents=True, exist_ok=True)
        database = root / 'tenant.db'
        return f"sqlite:///./{database.as_posix()}" if settings.development_sandbox else f"sqlite:///{database.resolve()}"
    return settings.tenant_database_url_template.format(
        slug=slug,
        db_name=db_name,
        db_user=quote_plus(db_user),
        db_password=quote_plus(db_password),
    )


class TenantDatabaseRegistry:
    def __init__(self) -> None:
        self._engines: dict[str, tuple[str, Engine, sessionmaker[Session]]] = {}
        self._lock = threading.RLock()

    def _load(self, congregation_id: str, *, for_credential_maintenance=False) -> Congregation:
        with ControlSessionLocal() as control:
            row = control.get(Congregation, congregation_id)
            if not row or (not for_credential_maintenance and row.status not in {
                CongregationStatus.active, CongregationStatus.provisioning,
            }):
                raise HTTPException(status_code=403, detail="Congregazione non disponibile")
            control.expunge(row)
            return row

    def get_congregation_by_slug(self, slug: str) -> Congregation | None:
        with ControlSessionLocal() as control:
            row = control.scalar(select(Congregation).where(Congregation.slug == slug))
            if row:
                control.expunge(row)
            return row

    def session_factory(self, congregation_id: str, *, for_credential_maintenance=False) -> tuple[Congregation, sessionmaker[Session]]:
        row = self._load(congregation_id, for_credential_maintenance=for_credential_maintenance)
        encrypted = row.encrypted_database_url
        with self._lock:
            cached = self._engines.get(congregation_id)
            if cached and cached[0] == encrypted:
                return row, cached[2]
            if cached:
                cached[1].dispose()
            url = decrypt_database_url(encrypted)
            connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
            engine = create_engine(url, future=True, pool_pre_ping=True, connect_args=connect_args)
            factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, class_=Session)
            self._engines[congregation_id] = (encrypted, engine, factory)
            return row, factory

    @contextmanager
    def session(self, congregation_id: str, *, for_credential_maintenance=False) -> Iterator[Session]:
        congregation, factory = self.session_factory(congregation_id, for_credential_maintenance=for_credential_maintenance)
        tokens = set_tenant_context(congregation.id, congregation.slug)
        try:
            with factory() as db:
                db.info["congregation_id"] = congregation.id
                db.info["congregation_slug"] = congregation.slug
                db.info["schema_version"] = congregation.schema_version
                db.info["tenant_data_root"] = str(tenant_data_root(congregation))
                yield db
        finally:
            reset_tenant_context(tokens)

    def dispose(self, congregation_id: str) -> None:
        with self._lock:
            cached = self._engines.pop(congregation_id, None)
            if cached:
                cached[1].dispose()

    def dispose_all(self) -> None:
        with self._lock:
            values = list(self._engines.values())
            self._engines.clear()
        for _, engine, _ in values:
            engine.dispose()


tenant_registry = TenantDatabaseRegistry()


def token_tenant_slug(raw_token: str | None) -> str | None:
    if not raw_token or not raw_token.startswith("mt1."):
        return None
    parts = raw_token.split(".", 2)
    if len(parts) != 3:
        return None
    try:
        return normalize_slug(parts[1])
    except ValueError:
        return None


def resolve_request_congregation(request: Request) -> Congregation | None:
    if request.url.path.startswith("/api/"):
        authorization = request.headers.get("authorization", "")
        if authorization.casefold().startswith("bearer "):
            slug = token_tenant_slug(authorization[7:].strip())
            if slug:
                return tenant_registry.get_congregation_by_slug(slug)
        return None
    congregation_id = request.session.get("congregation_id")
    return tenant_registry._load(congregation_id) if congregation_id else None


def tenant_data_root(congregation: Congregation | str) -> Path:
    settings = get_settings()
    name = congregation.data_root_name if isinstance(congregation, Congregation) else congregation
    root = (settings.data_root / "congregations" / name).resolve()
    root.mkdir(parents=True, exist_ok=True)
    for child in ("documents", "exports", "generator_runs", "catalog_staging", "catalog_revisions", "backups"):
        (root / child).mkdir(parents=True, exist_ok=True)
    return root


def current_tenant_data_root() -> Path:
    from app.tenant_context import current_congregation_id

    congregation_id = current_congregation_id()
    if not get_settings().multi_tenant_enabled or not congregation_id:
        return get_settings().data_root.resolve()
    row = tenant_registry._load(congregation_id)
    return tenant_data_root(row)


def tenant_data_root_for_session(db: Session | None = None) -> Path:
    if db is not None:
        configured = db.info.get("tenant_data_root")
        if configured:
            root = Path(configured).resolve()
            root.mkdir(parents=True, exist_ok=True)
            return root
    return current_tenant_data_root()
