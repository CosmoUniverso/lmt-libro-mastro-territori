from __future__ import annotations

import secrets
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session, selectinload

from app.bootstrap import seed_defaults
from app.config import get_settings
from app.control_models import (
    Congregation,
    CongregationStatus,
    GlobalAuditEvent,
    GlobalUser,
    UserCongregationMembership,
)
from app.models import (
    ApiToken,
    CatalogRevision,
    GenerationRun,
    Role,
    TerritoryAsset,
    TerritoryDocumentVersion,
    User,
)
from app.security import hash_password
from app.tenancy import (
    build_tenant_database_url,
    decrypt_database_url,
    encrypt_database_url,
    normalize_slug,
    tenant_data_root,
    tenant_registry,
)


def record_global_audit(
    db: Session,
    *,
    actor_user_id: str | None,
    action: str,
    entity_type: str,
    entity_id: str | None,
    payload: dict | None = None,
) -> None:
    db.add(
        GlobalAuditEvent(
            actor_user_id=actor_user_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            payload=payload or {},
        )
    )


def generate_temporary_password() -> str:
    # 24+ caratteri, alta entropia, senza valore globale condiviso.
    return "T!" + secrets.token_urlsafe(20)


def tenant_login_username(local_name: str, slug: str) -> str:
    clean = local_name.strip().casefold()
    suffix = "." + slug
    if clean.endswith(suffix):
        return clean
    return clean + suffix


def _tenant_identifiers(slug: str) -> tuple[str, str]:
    suffix = slug.replace("-", "_")
    return f"lmt_{suffix}"[:63], f"lmt_{suffix}_app"[:63]


def _create_postgresql_database(*, db_name: str, db_user: str, password: str) -> None:
    settings = get_settings()
    if not settings.tenant_database_admin_url:
        raise RuntimeError("TENANT_DATABASE_ADMIN_URL non configurato")
    engine = create_engine(settings.tenant_database_admin_url, isolation_level="AUTOCOMMIT", future=True)
    quote = engine.dialect.identifier_preparer.quote
    escaped_password = password.replace("'", "''")
    try:
        with engine.connect() as connection:
            exists = connection.scalar(text("SELECT 1 FROM pg_roles WHERE rolname=:name"), {"name": db_user})
            if exists:
                raise ValueError("Ruolo PostgreSQL congregazione già esistente")
            exists = connection.scalar(text("SELECT 1 FROM pg_database WHERE datname=:name"), {"name": db_name})
            if exists:
                raise ValueError("Database PostgreSQL congregazione già esistente")
            connection.exec_driver_sql(f"CREATE ROLE {quote(db_user)} LOGIN PASSWORD '{escaped_password}'")
            try:
                connection.exec_driver_sql(f"CREATE DATABASE {quote(db_name)} OWNER {quote(db_user)}")
            except Exception:
                connection.exec_driver_sql(f"DROP ROLE IF EXISTS {quote(db_user)}")
                raise
    finally:
        engine.dispose()


def _drop_postgresql_database(*, db_name: str, db_user: str) -> None:
    settings = get_settings()
    if not settings.tenant_database_admin_url:
        return
    engine = create_engine(settings.tenant_database_admin_url, isolation_level="AUTOCOMMIT", future=True)
    quote = engine.dialect.identifier_preparer.quote
    try:
        with engine.connect() as connection:
            connection.exec_driver_sql(f"DROP DATABASE IF EXISTS {quote(db_name)} WITH (FORCE)")
            connection.exec_driver_sql(f"DROP ROLE IF EXISTS {quote(db_user)}")
    finally:
        engine.dispose()


def _upgrade_tenant(url: str) -> str | None:
    project_root = Path(__file__).resolve().parents[2]
    cfg = Config(str(project_root / "alembic.ini"))
    cfg.set_main_option("script_location", str(project_root / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(cfg, "head")
    engine = create_engine(url, future=True)
    try:
        with engine.connect() as connection:
            return connection.scalar(text("SELECT version_num FROM alembic_version"))
    finally:
        engine.dispose()


def _seed_tenant_and_admin(
    url: str,
    *,
    username: str,
    password_hash: str,
    expires_at: datetime,
) -> User:
    engine = create_engine(
        url,
        future=True,
        pool_pre_ping=True,
        connect_args={"check_same_thread": False} if url.startswith("sqlite") else {},
    )
    try:
        from sqlalchemy.orm import Session

        with Session(engine, autoflush=False, expire_on_commit=False) as db:
            seed_defaults(db)
            role = db.scalar(select(Role).where(Role.name == "congregation_admin"))
            if not role:
                raise RuntimeError("Ruolo congregation_admin non creato")
            user = User(
                username=username,
                password_hash=password_hash,
                roles=[role],
                must_change_password=True,
                temporary_password_expires_at=expires_at,
            )
            db.add(user)
            db.commit()
            db.refresh(user)
            db.expunge(user)
            return user
    finally:
        engine.dispose()


def provision_congregation(
    control: Session,
    *,
    name: str,
    slug: str,
    actor_user_id: str,
    admin_username: str | None = None,
    admin_email: str | None = None,
) -> tuple[Congregation, GlobalUser, str]:
    settings = get_settings()
    clean_name = name.strip()
    clean_slug = normalize_slug(slug)
    if not clean_name:
        raise ValueError("Nome congregazione obbligatorio")
    if control.scalar(select(Congregation.id).where(Congregation.slug == clean_slug)):
        raise ValueError("Codice congregazione già presente")

    db_name, db_user = _tenant_identifiers(clean_slug)
    password = secrets.token_urlsafe(32)
    database_url = build_tenant_database_url(
        slug=clean_slug, db_name=db_name, db_user=db_user, db_password=password
    )
    congregation = Congregation(
        name=clean_name,
        slug=clean_slug,
        status=CongregationStatus.provisioning,
        database_name=db_name,
        database_user=db_user if settings.tenant_database_backend == "postgresql" else None,
        encrypted_database_url=encrypt_database_url(database_url),
        data_root_name=clean_slug,
        created_by_user_id=actor_user_id,
    )
    control.add(congregation)
    control.flush()
    record_global_audit(
        control,
        actor_user_id=actor_user_id,
        action="congregation.provisioning_started",
        entity_type="congregation",
        entity_id=congregation.id,
        payload={"name": clean_name, "slug": clean_slug, "database_name": db_name},
    )
    control.commit()

    created_postgres = False
    root = tenant_data_root(congregation)
    temporary_password = generate_temporary_password()
    expires_at = datetime.now(timezone.utc) + timedelta(hours=settings.tenant_temporary_password_hours)
    login_username = tenant_login_username(admin_username or "admin", clean_slug)
    password_hash = hash_password(temporary_password)
    try:
        if settings.tenant_database_backend == "postgresql":
            _create_postgresql_database(db_name=db_name, db_user=db_user, password=password)
            created_postgres = True
        schema_version = _upgrade_tenant(database_url)
        local_admin = _seed_tenant_and_admin(
            database_url,
            username=login_username,
            password_hash=password_hash,
            expires_at=expires_at,
        )
        global_admin = GlobalUser(
            username=login_username,
            email=admin_email.strip() if admin_email else None,
            password_hash=password_hash,
            is_general_admin=False,
            must_change_password=True,
            temporary_password_expires_at=expires_at,
        )
        control.add(global_admin)
        control.flush()
        control.add(
            UserCongregationMembership(
                user_id=global_admin.id,
                congregation_id=congregation.id,
                local_user_id=local_admin.id,
                role="congregation_admin",
            )
        )
        congregation.status = CongregationStatus.active
        congregation.schema_version = schema_version
        congregation.provisioned_at = datetime.now(timezone.utc)
        congregation.error_message = None
        record_global_audit(
            control,
            actor_user_id=actor_user_id,
            action="congregation.provisioned",
            entity_type="congregation",
            entity_id=congregation.id,
            payload={"admin_username": login_username, "schema_version": schema_version},
        )
        control.commit()
        control.refresh(congregation)
        control.refresh(global_admin)
        return congregation, global_admin, temporary_password
    except Exception as exc:
        control.rollback()
        congregation = control.get(Congregation, congregation.id)
        if congregation:
            congregation.status = CongregationStatus.failed
            congregation.error_message = str(exc)[:2000]
            record_global_audit(
                control,
                actor_user_id=actor_user_id,
                action="congregation.provisioning_failed",
                entity_type="congregation",
                entity_id=congregation.id,
                payload={"error": str(exc)[:1000]},
            )
            control.commit()
        if created_postgres:
            _drop_postgresql_database(db_name=db_name, db_user=db_user)
        elif settings.tenant_database_backend == "sqlite":
            db_path = Path(database_url.removeprefix("sqlite:///"))
            if db_path.exists():
                db_path.unlink()
        shutil.rmtree(root, ignore_errors=True)
        raise


def reset_congregation_admin_password(
    control: Session,
    *,
    congregation_id: str,
    global_user_id: str,
    actor_user_id: str,
) -> tuple[Congregation, GlobalUser, str]:
    membership = control.scalar(
        select(UserCongregationMembership)
        .options(
            selectinload(UserCongregationMembership.user),
            selectinload(UserCongregationMembership.congregation),
        )
        .where(
            UserCongregationMembership.congregation_id == congregation_id,
            UserCongregationMembership.user_id == global_user_id,
            UserCongregationMembership.role == "congregation_admin",
            UserCongregationMembership.is_active.is_(True),
        )
    )
    if not membership:
        raise ValueError("Amministratore della congregazione non trovato")

    local_user_id = membership.local_user_id
    temporary_password = generate_temporary_password()
    expires_at = datetime.now(timezone.utc) + timedelta(hours=get_settings().tenant_temporary_password_hours)
    password_hash = hash_password(temporary_password)
    old_local: tuple[str, bool, datetime | None] | None = None
    old_token_states: list[tuple[str, datetime | None]] = []

    with tenant_registry.session(congregation_id) as tenant:
        local = tenant.get(User, local_user_id)
        if not local or not local.is_active:
            raise ValueError("Account locale non disponibile")
        old_local = (local.password_hash, local.must_change_password, local.temporary_password_expires_at)
        local.password_hash = password_hash
        local.must_change_password = True
        local.temporary_password_expires_at = expires_at
        now = datetime.now(timezone.utc)
        for token in tenant.scalars(select(ApiToken).where(ApiToken.user_id == local.id)).all():
            old_token_states.append((token.id, token.revoked_at))
            if token.revoked_at is None:
                token.revoked_at = now
        tenant.commit()

    try:
        membership.user.password_hash = password_hash
        membership.user.must_change_password = True
        membership.user.temporary_password_expires_at = expires_at
        record_global_audit(
            control,
            actor_user_id=actor_user_id,
            action="congregation.admin_password_reset",
            entity_type="global_user",
            entity_id=membership.user.id,
            payload={"congregation_id": congregation_id},
        )
        control.commit()
    except Exception:
        control.rollback()
        if old_local is not None:
            with tenant_registry.session(congregation_id) as tenant:
                local = tenant.get(User, local_user_id)
                if local:
                    local.password_hash, local.must_change_password, local.temporary_password_expires_at = old_local
                for token_id, revoked_at in old_token_states:
                    token = tenant.get(ApiToken, token_id)
                    if token:
                        token.revoked_at = revoked_at
                tenant.commit()
        raise

    control.refresh(membership.user)
    control.refresh(membership.congregation)
    return membership.congregation, membership.user, temporary_password


def set_congregation_status(
    control: Session,
    *,
    congregation_id: str,
    active: bool,
    actor_user_id: str,
) -> Congregation:
    row = control.get(Congregation, congregation_id)
    if not row:
        raise ValueError("Congregazione non trovata")
    row.status = CongregationStatus.active if active else CongregationStatus.suspended
    row.suspended_at = None if active else datetime.now(timezone.utc)
    record_global_audit(
        control,
        actor_user_id=actor_user_id,
        action="congregation.activated" if active else "congregation.suspended",
        entity_type="congregation",
        entity_id=row.id,
        payload={"slug": row.slug},
    )
    control.commit()
    tenant_registry.dispose(row.id)
    control.refresh(row)
    return row


def congregation_health(control: Session, congregation_id: str) -> dict:
    row = control.get(Congregation, congregation_id)
    if not row:
        raise ValueError("Congregazione non trovata")
    result = {"database": "error", "schema_version": None, "error": None}
    try:
        url = decrypt_database_url(row.encrypted_database_url)
        engine = create_engine(
            url,
            future=True,
            pool_pre_ping=True,
            connect_args={"check_same_thread": False} if url.startswith("sqlite") else {},
        )
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
                result["schema_version"] = connection.scalar(text("SELECT version_num FROM alembic_version"))
                result["database"] = "ok"
        finally:
            engine.dispose()
        row.last_health_at = datetime.now(timezone.utc)
        row.schema_version = result["schema_version"]
        row.error_message = None
    except Exception as exc:
        result["error"] = str(exc)
        row.error_message = str(exc)[:2000]
    control.commit()
    return result


def list_congregations(control: Session) -> list[Congregation]:
    return list(
        control.scalars(
            select(Congregation)
            .options(selectinload(Congregation.memberships))
            .order_by(Congregation.name)
        ).all()
    )


_TENANT_DATA_DIRECTORIES = (
    "documents", "exports", "generator_runs", "catalog_staging",
    "catalog_revisions", "backups",
)


def _copy_existing_data(source_root: Path, target_root: Path) -> None:
    source = source_root.expanduser().resolve()
    target = target_root.resolve()
    if not source.is_dir():
        raise ValueError(f"Directory dati sorgente non trovata: {source}")
    if source == target:
        return
    for name in _TENANT_DATA_DIRECTORIES:
        source_child = source / name
        if source_child.exists():
            if not source_child.is_dir():
                raise ValueError(f"Percorso dati non valido: {source_child}")
            shutil.copytree(source_child, target / name, dirs_exist_ok=True)


def _relocate_path(value: str | None, source_root: Path, target_root: Path) -> str | None:
    if not value:
        return value
    source = source_root.expanduser().resolve()
    raw = Path(value)
    candidate = raw.expanduser().resolve() if raw.is_absolute() else (source / raw).resolve()
    try:
        relative = candidate.relative_to(source)
    except ValueError:
        return value
    return str((target_root.resolve() / relative).resolve())


def _relocate_existing_database_paths(tenant: Session, source_root: Path, target_root: Path) -> int:
    mappings = (
        (GenerationRun, ("output_dir", "workbook_path", "global_map_path", "log_path")),
        (TerritoryDocumentVersion, ("map_path", "table_path", "combined_pdf_path")),
        (CatalogRevision, (
            "staging_dir", "published_dir", "workbook_path", "source_map_path",
            "global_map_path", "media_archive_path", "backup_path",
        )),
        (TerritoryAsset, ("storage_path",)),
    )
    changed = 0
    for model, attributes in mappings:
        for row in tenant.scalars(select(model)).all():
            for attribute in attributes:
                old_value = getattr(row, attribute)
                new_value = _relocate_path(old_value, source_root, target_root)
                if new_value != old_value:
                    setattr(row, attribute, new_value)
                    changed += 1
    return changed


def adopt_existing_database(
    control: Session,
    *,
    name: str,
    slug: str,
    database_url: str,
    actor_user_id: str,
    source_data_root: Path | None = None,
) -> Congregation:
    clean_slug = normalize_slug(slug)
    if control.scalar(select(Congregation.id).where(Congregation.slug == clean_slug)):
        raise ValueError("Codice congregazione già presente")
    # Aggiorna prima lo schema: i modelli v0.11 non possono leggere in sicurezza un database v0.10.
    schema_version = _upgrade_tenant(database_url)
    engine = create_engine(
        database_url,
        future=True,
        connect_args={"check_same_thread": False} if database_url.startswith("sqlite") else {},
    )
    try:
        with Session(engine, autoflush=False, expire_on_commit=False) as tenant:
            seed_defaults(tenant)
            users = tenant.scalars(select(User).options(selectinload(User.roles)).where(User.is_active.is_(True))).all()
            if not users:
                raise ValueError("Il database esistente non contiene utenti attivi")
            row = Congregation(
                name=name.strip(),
                slug=clean_slug,
                status=CongregationStatus.active,
                database_name=Path(database_url).name if database_url.startswith("sqlite") else _tenant_identifiers(clean_slug)[0],
                database_user=None,
                encrypted_database_url=encrypt_database_url(database_url),
                data_root_name=clean_slug,
                schema_version=schema_version,
                created_by_user_id=actor_user_id,
                provisioned_at=datetime.now(timezone.utc),
            )
            control.add(row)
            control.flush()
            target_root = tenant_data_root(row)
            relocated_paths = 0
            if source_data_root is not None:
                _copy_existing_data(source_data_root, target_root)
                relocated_paths = _relocate_existing_database_paths(tenant, source_data_root, target_root)
                tenant.commit()
            for local in users:
                login = tenant_login_username(local.username, clean_slug)
                existing = control.scalar(select(GlobalUser).where(func.lower(GlobalUser.username) == login))
                if existing:
                    raise ValueError(f"Nome utente globale già presente: {login}")
                global_user = GlobalUser(
                    username=login,
                    email=local.email,
                    password_hash=local.password_hash,
                    is_general_admin=False,
                    must_change_password=local.must_change_password,
                    temporary_password_expires_at=local.temporary_password_expires_at,
                )
                control.add(global_user)
                control.flush()
                role = "congregation_admin" if local.has_role("admin") else next(
                    (r.name for r in local.roles), "viewer"
                )
                control.add(
                    UserCongregationMembership(
                        user_id=global_user.id,
                        congregation_id=row.id,
                        local_user_id=local.id,
                        role=role,
                    )
                )
            record_global_audit(
                control,
                actor_user_id=actor_user_id,
                action="congregation.adopted",
                entity_type="congregation",
                entity_id=row.id,
                payload={
                    "slug": clean_slug,
                    "users": len(users),
                    "source_data_root": str(source_data_root.resolve()) if source_data_root else None,
                    "relocated_paths": relocated_paths,
                },
            )
            control.commit()
            control.refresh(row)
            return row
    finally:
        engine.dispose()


def upgrade_congregation(control: Session, *, congregation_id: str, actor_user_id: str | None) -> dict:
    row = control.get(Congregation, congregation_id)
    if not row:
        raise ValueError("Congregazione non trovata")
    tenant_registry.dispose(row.id)
    url = decrypt_database_url(row.encrypted_database_url)
    try:
        version = _upgrade_tenant(url)
        row.schema_version = version
        row.error_message = None
        result = {"id": row.id, "slug": row.slug, "status": "ok", "schema_version": version}
        record_global_audit(
            control, actor_user_id=actor_user_id, action="congregation.schema_upgraded",
            entity_type="congregation", entity_id=row.id, payload={"schema_version": version}
        )
    except Exception as exc:
        row.error_message = str(exc)[:2000]
        result = {"id": row.id, "slug": row.slug, "status": "error", "error": str(exc)}
        record_global_audit(
            control, actor_user_id=actor_user_id, action="congregation.schema_upgrade_failed",
            entity_type="congregation", entity_id=row.id, payload={"error": str(exc)[:1000]}
        )
    control.commit()
    return result


def upgrade_all_congregations(control: Session, *, actor_user_id: str | None) -> list[dict]:
    rows = control.scalars(
        select(Congregation).where(Congregation.status.in_([CongregationStatus.active, CongregationStatus.suspended])).order_by(Congregation.slug)
    ).all()
    return [upgrade_congregation(control, congregation_id=row.id, actor_user_id=actor_user_id) for row in rows]
