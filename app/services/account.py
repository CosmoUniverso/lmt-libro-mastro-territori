import hmac
from contextlib import ExitStack

from sqlalchemy import select

from app.control_models import UserCongregationMembership
from app.models import User
from app.services.audit import record_audit
from app.services.congregations import record_global_audit
from app.tenancy import tenant_registry


def credential_stamp(identity: str, password_hash: str, secret: str) -> str:
    return hmac.digest(secret.encode(), f"web-session:{identity}:{password_hash}".encode(), "sha256").hex()


def valid_credential_stamp(session, identity, password_hash, secret, *, field="credential_stamp"):
    proof = session.get(field)
    return isinstance(proof, str) and hmac.compare_digest(proof, credential_stamp(identity, password_hash, secret))


def replace_global_credential(control, user, new_hash):
    """Keep local hashes compatible with the previous binaries and commit the authority last."""
    memberships = control.scalars(select(UserCongregationMembership).where(
        UserCongregationMembership.user_id == user.id
    ).order_by(UserCongregationMembership.congregation_id)).all()
    with ExitStack() as stack:
        mirrors = []
        for membership in memberships:
            db = stack.enter_context(tenant_registry.session(membership.congregation_id, for_credential_maintenance=True))
            local = db.get(User, membership.local_user_id)
            if not local:
                raise ValueError("Account locale mancante. Contatta un amministratore.")
            mirrors.append((db, local, local.password_hash))
        committed = []
        try:
            for db, local, old_hash in mirrors:
                local.password_hash = new_hash
                db.commit()
                committed.append((db, local, old_hash))
            user.password_hash = new_hash
            record_global_audit(control, actor_user_id=user.id, action="user.credential_changed",
                                entity_type="user", entity_id=user.id)
            control.commit()
        except Exception:
            control.rollback()
            # A lost acknowledgement after a central commit must not reverse the mirrors.
            if user.password_hash != new_hash:
                for db, local, old_hash in committed:
                    local.password_hash = old_hash
                    db.commit()
            else:
                return
            raise


def replace_local_credential(db, user, new_hash):
    user.password_hash = new_hash
    record_audit(db, actor_user_id=user.id, action="user.credential_changed", entity_type="user", entity_id=user.id)
    db.commit()
