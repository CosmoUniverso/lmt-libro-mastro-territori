from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models import Role, User
from app.security import hash_password
from app.services.audit import record_audit


def normalize_username(value: str) -> str:
    return value.strip().casefold()


def _roles(db: Session, names: list[str]) -> list[Role]:
    unique = sorted(set(names))
    rows = db.scalars(select(Role).where(Role.name.in_(unique))).all() if unique else []
    found = {row.name for row in rows}
    missing = [name for name in unique if name not in found]
    if missing:
        raise ValueError("Ruoli non validi: " + ", ".join(missing))
    return rows


def _active_admin_count(db: Session, *, exclude_user_id: str | None = None) -> int:
    statement = (
        select(func.count(func.distinct(User.id)))
        .join(User.roles)
        .where(User.is_active.is_(True), Role.name == "admin")
    )
    if exclude_user_id:
        statement = statement.where(User.id != exclude_user_id)
    return int(db.scalar(statement) or 0)


def create_user(
    db: Session,
    *,
    username: str,
    password: str,
    role_names: list[str],
    actor_user_id: str | None,
    email: str | None = None,
) -> User:
    normalized = normalize_username(username)
    if not normalized:
        raise ValueError("Nome utente obbligatorio")
    if len(password) < 10:
        raise ValueError("La password deve contenere almeno 10 caratteri")
    if db.scalar(select(User.id).where(func.lower(User.username) == normalized)):
        raise ValueError("Nome utente già presente")
    roles = _roles(db, role_names or ["viewer"])
    user = User(
        username=normalized,
        email=email.strip() if email else None,
        password_hash=hash_password(password),
        roles=roles,
    )
    db.add(user)
    db.flush()
    record_audit(
        db,
        actor_user_id=actor_user_id,
        action="user.created",
        entity_type="user",
        entity_id=user.id,
        payload={"username": normalized, "roles": [role.name for role in roles]},
    )
    db.commit()
    return get_user(db, user.id)


def get_user(db: Session, user_id: str) -> User:
    row = db.scalar(select(User).options(selectinload(User.roles)).where(User.id == user_id))
    if not row:
        raise ValueError("Utente non trovato")
    return row


def set_user_roles(
    db: Session,
    *,
    user_id: str,
    role_names: list[str],
    actor_user_id: str | None,
) -> User:
    user = get_user(db, user_id)
    roles = _roles(db, role_names or ["viewer"])
    removing_admin = user.has_role("admin") and not any(role.name == "admin" for role in roles)
    if removing_admin and _active_admin_count(db, exclude_user_id=user.id) == 0:
        raise ValueError("Impossibile rimuovere l'ultimo amministratore attivo")
    before = sorted(role.name for role in user.roles)
    user.roles = roles
    record_audit(
        db,
        actor_user_id=actor_user_id,
        action="user.roles_updated",
        entity_type="user",
        entity_id=user.id,
        payload={"before": before, "after": sorted(role.name for role in roles)},
    )
    db.commit()
    return get_user(db, user.id)


def set_user_active(
    db: Session,
    *,
    user_id: str,
    active: bool,
    actor_user_id: str | None,
) -> User:
    user = get_user(db, user_id)
    if not active and user.has_role("admin") and _active_admin_count(db, exclude_user_id=user.id) == 0:
        raise ValueError("Impossibile disattivare l'ultimo amministratore attivo")
    user.is_active = active
    record_audit(
        db,
        actor_user_id=actor_user_id,
        action="user.activated" if active else "user.deactivated",
        entity_type="user",
        entity_id=user.id,
        payload={"username": user.username},
    )
    db.commit()
    return get_user(db, user.id)


def reset_user_password(
    db: Session,
    *,
    user_id: str,
    password: str,
    actor_user_id: str | None,
) -> User:
    if len(password) < 10:
        raise ValueError("La password deve contenere almeno 10 caratteri")
    user = get_user(db, user_id)
    user.password_hash = hash_password(password)
    record_audit(
        db,
        actor_user_id=actor_user_id,
        action="user.password_reset",
        entity_type="user",
        entity_id=user.id,
        payload={"username": user.username},
    )
    db.commit()
    return get_user(db, user.id)
