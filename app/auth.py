from __future__ import annotations

import re
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app import TENANT_SCHEMA_REVISION
from app.config import get_settings
from app.control_db import ControlSessionLocal
from app.control_models import GlobalUser, UserCongregationMembership
from app.db import SessionLocal
from app.models import User
from app.private_pin import pin_session_key, private_request
from app.security import authenticate_api_token
from app.services.global_auth import authenticate_global_api_token
from app.services.account import valid_credential_stamp
from app.services.interface_layout import effective_layout, layout_role
from app.tenancy import tenant_registry, token_tenant_slug

settings = get_settings()

bearer_scheme = HTTPBearer(
    auto_error=False,
    scheme_name="LMTBearer",
    description="Token API LMT. Inserire il token senza il prefisso 'Bearer'.",
)

_LIGHT_READ = {"/", "/login", "/dashboard", "/catalogo", "/search", "/availability", "/account"}
_LIGHT_DETAIL = re.compile(r"/territories/[0-9a-f-]{36}")
_LIGHT_RETURN = re.compile(r"/assignments/[0-9a-f-]{36}/return")
_DESK_READ = re.compile(r"/desk/territories/[0-9a-f-]{36}/(?:sheet|front|back)")
_SYNC_ITEM = re.compile(r"/sync/operations/[0-9a-f-]{36}")


def can_read_desk_sheets(user):
    return user.territory_light or user.has_role("admin", "territory_department")


def _light_web_allowed(request):
    method, path = request.method, request.url.path
    if method in {"GET", "HEAD"}:
        return (path in _LIGHT_READ or _LIGHT_DETAIL.fullmatch(path) or _DESK_READ.fullmatch(path)
                or path in {"/sync/state", "/sync/operations"} or _SYNC_ITEM.fullmatch(path))
    if method == "POST":
        return path in {"/logout", "/account", "/assignments/checkout", "/sync/operations"} or _LIGHT_RETURN.fullmatch(path)
    if method == "DELETE":
        return _SYNC_ITEM.fullmatch(path)
    return False


def _detached_local_user(db, user_id: str) -> User | None:
    row = db.scalar(select(User).options(selectinload(User.roles)).where(User.id == user_id))
    if row:
        db.expunge(row)
    return row


def current_web_user(request: Request) -> User | None:
    user_id = request.session.get("user_id")
    if not user_id:
        return None
    central_hash = None
    if settings.multi_tenant_enabled:
        congregation_id = request.session.get("congregation_id")
        if not congregation_id:
            request.session.clear()
            return None
        try:
            with ControlSessionLocal() as control:
                central = control.scalar(select(GlobalUser).join(UserCongregationMembership).where(
                    GlobalUser.id == request.session.get("global_user_id"), GlobalUser.is_active.is_(True),
                    UserCongregationMembership.congregation_id == congregation_id,
                    UserCongregationMembership.local_user_id == user_id,
                    UserCongregationMembership.is_active.is_(True),
                ))
                if not central or not valid_credential_stamp(
                    request.session, central.id, central.password_hash, settings.secret_key, field="central_credential_stamp",
                ):
                    request.session.clear()
                    return None
                central_hash = central.password_hash
            with tenant_registry.session(congregation_id) as db:
                user = _detached_local_user(db, user_id)
                if user and db.info.get("schema_version") == TENANT_SCHEMA_REVISION:
                    request.state.role_layout = effective_layout(db, layout_role(user))
        except Exception:
            request.session.clear()
            return None
    else:
        with SessionLocal() as db:
            user = _detached_local_user(db, user_id)
            if user:
                request.state.role_layout = effective_layout(db, layout_role(user))
    if not user or not user.is_active:
        request.session.clear()
        return None
    if not valid_credential_stamp(request.session, user.id, user.password_hash, settings.secret_key):
        request.session.clear()
        return None
    proof = pin_session_key(central_hash or user.password_hash)
    if proof != request.session.get("private_pin") or (proof and (
        not user.territory_light or not private_request(request, settings)
    )):
        request.session.clear()
        return None
    if user.territory_light and not _light_web_allowed(request):
        raise HTTPException(status_code=403, detail="Funzione riservata a un altro ruolo")
    if settings.multi_tenant_enabled and user.must_change_password:
        request.session["password_change_required"] = True
    return user


def current_general_web_user(request: Request) -> GlobalUser | None:
    global_user_id = request.session.get("global_user_id")
    if not global_user_id or not request.session.get("is_general_admin"):
        return None
    with ControlSessionLocal() as db:
        row = db.get(GlobalUser, global_user_id)
        if not row or not row.is_active or not row.is_general_admin or not valid_credential_stamp(
            request.session, row.id, row.password_hash, settings.secret_key
        ):
            request.session.clear()
            return None
        db.expunge(row)
        return row


def require_web_user(user: User | None = Depends(current_web_user)) -> User:
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED)
    return user


def require_general_web_user(user: GlobalUser | None = Depends(current_general_web_user)) -> GlobalUser:
    if not user:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN)
    return user


def require_api_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> User:
    if not credentials or credentials.scheme.casefold() != "bearer":
        raise HTTPException(
            status_code=401,
            detail={"code": "bearer_token_required", "message": "Bearer token richiesto"},
            headers={"WWW-Authenticate": "Bearer"},
        )
    raw = credentials.credentials.strip()
    if settings.multi_tenant_enabled:
        slug = token_tenant_slug(raw)
        congregation = tenant_registry.get_congregation_by_slug(slug) if slug else None
        if not congregation:
            raise HTTPException(
                status_code=401,
                detail={"code": "invalid_tenant_token", "message": "Token privo di congregazione valida"},
                headers={"WWW-Authenticate": "Bearer"},
            )
        request.state.congregation = congregation
        with tenant_registry.session(congregation.id) as db:
            user = authenticate_api_token(db, raw)
            if user:
                user = _detached_local_user(db, user.id)
    else:
        with SessionLocal() as db:
            user = authenticate_api_token(db, raw)
            if user:
                user = _detached_local_user(db, user.id)
    if not user:
        raise HTTPException(
            status_code=401,
            detail={"code": "invalid_api_token", "message": "Token non valido"},
            headers={"WWW-Authenticate": "Bearer"},
        )
    if user.territory_light:
        raise HTTPException(status_code=403, detail="Il ruolo Reparto Territori usa lo sportello web")
    if settings.multi_tenant_enabled and user.must_change_password:
        raise HTTPException(
            status_code=403,
            detail={"code": "password_change_required", "message": "Cambio password obbligatorio"},
        )
    return user


def require_general_api_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> GlobalUser:
    if not credentials or credentials.scheme.casefold() != "bearer":
        raise HTTPException(status_code=401, detail={"code": "bearer_token_required", "message": "Bearer token richiesto"})
    with ControlSessionLocal() as db:
        user = authenticate_global_api_token(db, credentials.credentials.strip())
        if user:
            db.expunge(user)
    if not user:
        raise HTTPException(status_code=401, detail={"code": "invalid_global_token", "message": "Token globale non valido"})
    return user


def require_roles(user: User, *roles: str) -> None:
    if not user.has_role("admin", "congregation_admin", *roles):
        raise HTTPException(
            status_code=403,
            detail={"code": "insufficient_role", "message": "Permesso insufficiente", "required_roles": list(roles)},
        )
