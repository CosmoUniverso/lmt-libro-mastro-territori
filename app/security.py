import hashlib
import secrets
from datetime import datetime, timezone

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import get_settings
from app.models import ApiToken, User
from app.tenant_context import current_congregation_slug

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def generate_api_token(db: Session, user: User, name: str) -> str:
    if user.territory_light:
        raise ValueError("Il ruolo Reparto Territori non può creare token API")
    slug = (db.info.get("congregation_slug") or current_congregation_slug()) if get_settings().multi_tenant_enabled else None
    raw = (f"mt1.{slug}." if slug else "mt_") + secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    token = ApiToken(
        user_id=user.id,
        name=name,
        prefix=raw[:12],
        token_hash=token_hash,
    )
    db.add(token)
    db.commit()
    return raw


def authenticate_api_token(db: Session, raw: str) -> User | None:
    token_hash = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    token = db.scalar(
        select(ApiToken).options(selectinload(ApiToken.user).selectinload(User.roles)).where(ApiToken.token_hash == token_hash, ApiToken.revoked_at.is_(None))
    )
    if not token or not token.user.is_active:
        return None
    token.last_used_at = datetime.now(timezone.utc)
    db.commit()
    return token.user
