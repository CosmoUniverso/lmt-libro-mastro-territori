from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.control_models import GlobalApiToken, GlobalUser, UserCongregationMembership
from app.security import hash_password, verify_password


def normalize_global_username(value: str) -> str:
    return value.strip().casefold()


def create_general_admin(db: Session, *, username: str, password: str, email: str | None = None) -> GlobalUser:
    normalized = normalize_global_username(username)
    if not normalized:
        raise ValueError("Nome utente obbligatorio")
    if len(password) < 12:
        raise ValueError("La password deve contenere almeno 12 caratteri")
    if db.scalar(select(GlobalUser.id).where(func.lower(GlobalUser.username) == normalized)):
        raise ValueError("Nome utente già presente")
    row = GlobalUser(
        username=normalized,
        email=email.strip() if email else None,
        password_hash=hash_password(password),
        is_general_admin=True,
        must_change_password=False,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def authenticate_global_user(db: Session, username: str, password: str, *, verifier=verify_password) -> GlobalUser | None:
    normalized = normalize_global_username(username)
    row = db.scalar(
        select(GlobalUser)
        .options(selectinload(GlobalUser.memberships).selectinload(UserCongregationMembership.congregation))
        .where(func.lower(GlobalUser.username) == normalized, GlobalUser.is_active.is_(True))
    )
    if not row or not verifier(row.password_hash, password):
        return None
    expires = row.temporary_password_expires_at
    if row.must_change_password and expires:
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        if expires <= datetime.now(timezone.utc):
            return None
    return row


def generate_global_api_token(db: Session, user: GlobalUser, name: str) -> str:
    if not user.is_general_admin:
        raise ValueError("Il token globale richiede un amministratore generale")
    raw = "glt_" + secrets.token_urlsafe(40)
    row = GlobalApiToken(
        user_id=user.id,
        name=name,
        prefix=raw[:16],
        token_hash=hashlib.sha256(raw.encode("utf-8")).hexdigest(),
    )
    db.add(row)
    db.commit()
    return raw


def authenticate_global_api_token(db: Session, raw: str) -> GlobalUser | None:
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    token = db.scalar(
        select(GlobalApiToken)
        .options(selectinload(GlobalApiToken.user))
        .where(GlobalApiToken.token_hash == digest, GlobalApiToken.revoked_at.is_(None))
    )
    if not token or not token.user.is_active or not token.user.is_general_admin:
        return None
    token.last_used_at = datetime.now(timezone.utc)
    db.commit()
    return token.user
