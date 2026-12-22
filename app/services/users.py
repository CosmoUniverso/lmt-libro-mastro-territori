from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.config import get_settings
from app.control_db import ControlSessionLocal
from app.control_models import Congregation, GlobalUser, UserCongregationMembership
from app.models import Role, User
from app.private_pin import is_pin, make_pin
from app.tenant_context import current_congregation_id, current_congregation_slug
from app.security import hash_password
from app.services.audit import record_audit


def normalize_username(value: str) -> str:
    return value.strip().casefold()


def _tenant_username(db: Session, value: str) -> str:
    normalized = normalize_username(value)
    slug = db.info.get("congregation_slug") or current_congregation_slug()
    if get_settings().multi_tenant_enabled and slug and not normalized.endswith("." + slug):
        normalized = normalized + "." + slug
    return normalized


def _membership_role(user: User) -> str:
    if user.has_role("admin", "congregation_admin"):
        return "congregation_admin"
    return sorted((role.name for role in user.roles), key=str.casefold)[0] if user.roles else "viewer"


def _create_global_identity(user: User, tenant_db: Session) -> None:
    congregation_id = tenant_db.info.get("congregation_id") or current_congregation_id()
    if not get_settings().multi_tenant_enabled or not congregation_id:
        return
    with ControlSessionLocal() as control:
        congregation = control.get(Congregation, congregation_id)
        if not congregation:
            raise ValueError("Congregazione non registrata nel database centrale")
        if control.scalar(select(GlobalUser.id).where(func.lower(GlobalUser.username) == user.username.casefold())):
            raise ValueError("Nome utente già usato in un'altra congregazione")
        global_user = GlobalUser(
            username=user.username,
            email=user.email,
            password_hash=user.password_hash,
            is_active=user.is_active,
            must_change_password=user.must_change_password,
            temporary_password_expires_at=user.temporary_password_expires_at,
        )
        control.add(global_user)
        control.flush()
        control.add(UserCongregationMembership(
            user_id=global_user.id, congregation_id=congregation_id,
            local_user_id=user.id, role=_membership_role(user), is_active=user.is_active
        ))
        control.commit()


def _sync_global_identity(user: User, tenant_db: Session) -> None:
    congregation_id = tenant_db.info.get("congregation_id") or current_congregation_id()
    if not get_settings().multi_tenant_enabled or not congregation_id:
        return
    with ControlSessionLocal() as control:
        membership = control.scalar(
            select(UserCongregationMembership)
            .where(
                UserCongregationMembership.congregation_id == congregation_id,
                UserCongregationMembership.local_user_id == user.id,
            )
        )
        if not membership:
            _create_global_identity(user, tenant_db)
            return
        global_user = control.get(GlobalUser, membership.user_id)
        if not global_user:
            raise ValueError("Identità globale mancante")
        global_user.username = user.username
        global_user.email = user.email
        global_user.password_hash = user.password_hash
        global_user.is_active = user.is_active
        global_user.must_change_password = user.must_change_password
        global_user.temporary_password_expires_at = user.temporary_password_expires_at
        membership.role = _membership_role(user)
        membership.is_active = user.is_active
        control.commit()


def _roles(db: Session, names: list[str]) -> list[Role]:
    unique = sorted(set(names))
    if "territory_light" in unique and len(unique) != 1:
        raise ValueError("Reparto Territori è un ruolo esclusivo. Deseleziona gli altri ruoli.")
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
        .where(User.is_active.is_(True), Role.name.in_(["admin", "congregation_admin"]))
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
    private_pin: bool = False,
) -> User:
    requested_roles = role_names or ["viewer"]
    light = set(requested_roles) == {"territory_light"}
    normalized = normalize_username(username) if light else _tenant_username(db, username)
    if not normalized:
        raise ValueError("Nome utente obbligatorio")
    if len(normalized) > 100:
        raise ValueError("Nome utente troppo lungo")
    password_hash = _user_secret(password, light, private_pin)
    if db.scalar(select(User.id).where(func.lower(User.username) == normalized)):
        raise ValueError("Nome utente già presente")
    if get_settings().multi_tenant_enabled:
        requested_roles = ["congregation_admin" if name == "admin" else name for name in requested_roles]
    roles = _roles(db, requested_roles)
    user = User(
        username=normalized,
        email=email.strip() if email else None,
        password_hash=password_hash,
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
    created = get_user(db, user.id)
    try:
        _create_global_identity(created, db)
    except Exception:
        db.delete(created)
        db.commit()
        raise
    return created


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
    requested_roles = role_names or ["viewer"]
    if get_settings().multi_tenant_enabled:
        requested_roles = ["congregation_admin" if name == "admin" else name for name in requested_roles]
    roles = _roles(db, requested_roles)
    if is_pin(user.password_hash) and {role.name for role in roles} != {"territory_light"}:
        raise ValueError("Imposta prima una password lunga prima di cambiare il ruolo")
    removing_admin = user.has_role("admin") and not any(role.name in {"admin", "congregation_admin"} for role in roles)
    if removing_admin and _active_admin_count(db, exclude_user_id=user.id) == 0:
        raise ValueError("Impossibile rimuovere l'ultimo amministratore attivo")
    before = sorted(role.name for role in user.roles)
    user.roles = roles
    if not user.has_role("operator") or user.has_role("admin"):
        user.can_manage_movements = False
        user.can_manage_people = False
    record_audit(
        db,
        actor_user_id=actor_user_id,
        action="user.roles_updated",
        entity_type="user",
        entity_id=user.id,
        payload={"before": before, "after": sorted(role.name for role in roles)},
    )
    db.commit()
    updated = get_user(db, user.id)
    _sync_global_identity(updated, db)
    return updated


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
    updated = get_user(db, user.id)
    _sync_global_identity(updated, db)
    return updated


def set_operator_capabilities(db: Session, *, user_id: str, movements: bool, people: bool, actor: User) -> User:
    if not actor.has_role("admin"):
        raise PermissionError("Serve un amministratore della congregazione")
    user = get_user(db, user_id)
    if not user.has_role("operator") or user.has_role("admin"):
        raise ValueError("Le autorizzazioni si assegnano soltanto agli operatori")
    before = {"movements": user.can_manage_movements, "people": user.can_manage_people}
    user.can_manage_movements = movements
    user.can_manage_people = people
    record_audit(db, actor_user_id=actor.id, action="user.operator_capabilities", entity_type="user",
                 entity_id=user.id, payload={"before": before, "after": {"movements": movements, "people": people}})
    db.commit()
    return user


def reset_user_password(
    db: Session,
    *,
    user_id: str,
    password: str,
    actor_user_id: str | None,
    private_pin: bool = False,
) -> User:
    user = get_user(db, user_id)
    user.password_hash = _user_secret(password, user.territory_light, private_pin)
    if user.territory_light:
        user.must_change_password = False
        user.temporary_password_expires_at = None
    record_audit(
        db,
        actor_user_id=actor_user_id,
        action="user.password_reset",
        entity_type="user",
        entity_id=user.id,
        payload={"username": user.username, "private_pin": private_pin},
    )
    db.commit()
    updated = get_user(db, user.id)
    _sync_global_identity(updated, db)
    return updated


def _user_secret(value, light, private_pin):
    if private_pin:
        settings = get_settings()
        if not light or not settings.session_https_only or not settings.pin_private_hosts or not settings.pin_private_networks:
            raise ValueError("Il PIN è disponibile per Reparto Territori su un ingresso HTTPS privato configurato")
        return make_pin(value)
    if not 10 <= len(value) <= 1024:
        raise ValueError("La password deve contenere da 10 a 1024 caratteri")
    return hash_password(value)
