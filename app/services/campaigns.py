from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Campaign, Tag
from app.services.audit import record_audit
from app.timeutils import ensure_utc


def create_campaign(
    db: Session,
    *,
    name: str,
    description: str | None,
    starts_at: datetime | None,
    ends_at: datetime | None,
    actor_user_id: str | None,
) -> Campaign:
    clean_name = " ".join(name.split())
    if not clean_name:
        raise ValueError("Nome campagna obbligatorio")
    if starts_at and ends_at and ends_at < starts_at:
        raise ValueError("La fine della campagna non può precedere l'inizio")
    if db.scalar(select(Campaign.id).where(func.lower(Campaign.name) == clean_name.casefold())):
        raise ValueError("Campagna già presente")
    row = Campaign(
        name=clean_name,
        description=description.strip() if description else None,
        starts_at=starts_at,
        ends_at=ends_at,
    )
    db.add(row)
    db.flush()
    record_audit(
        db,
        actor_user_id=actor_user_id,
        action="campaign.created",
        entity_type="campaign",
        entity_id=row.id,
        payload={"name": row.name},
    )
    db.commit()
    return row


def set_campaign_active(
    db: Session,
    *,
    campaign_id: str,
    active: bool,
    actor_user_id: str | None,
) -> Campaign:
    row = db.get(Campaign, campaign_id)
    if not row:
        raise ValueError("Campagna non trovata")
    row.is_active = active
    record_audit(
        db,
        actor_user_id=actor_user_id,
        action="campaign.activated" if active else "campaign.archived",
        entity_type="campaign",
        entity_id=row.id,
        payload={"name": row.name},
    )
    db.commit()
    return row


def update_campaign(
    db: Session, campaign_id: str, *, name: str, description: str | None,
    starts_at: datetime | None, ends_at: datetime | None, actor_user_id: str,
) -> Campaign:
    row = db.get(Campaign, campaign_id)
    if row is None:
        raise ValueError("Campagna non trovata")
    clean_name = " ".join(name.split())
    if not 1 <= len(clean_name) <= 200:
        raise ValueError("Il nome della campagna deve contenere da 1 a 200 caratteri")
    if starts_at and ends_at and ensure_utc(ends_at) < ensure_utc(starts_at):
        raise ValueError("La fine della campagna non può precedere l'inizio")
    if db.scalar(select(Campaign.id).where(Campaign.id != row.id, func.lower(Campaign.name) == clean_name.casefold())):
        raise ValueError("Campagna già presente")
    row.name = clean_name
    row.description = description.strip() if description else None
    row.starts_at = starts_at
    row.ends_at = ends_at
    record_audit(db, actor_user_id=actor_user_id, action="campaign.updated", entity_type="campaign", entity_id=row.id)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ValueError("Campagna già presente") from exc
    return row


def create_tag(db: Session, *, name: str, actor_user_id: str | None) -> Tag:
    clean_name = " ".join(name.split())
    if not clean_name:
        raise ValueError("Nome tag obbligatorio")
    if db.scalar(select(Tag.id).where(func.lower(Tag.name) == clean_name.casefold())):
        raise ValueError("Tag già presente")
    row = Tag(name=clean_name)
    db.add(row)
    db.flush()
    record_audit(
        db,
        actor_user_id=actor_user_id,
        action="tag.created",
        entity_type="tag",
        entity_id=row.id,
        payload={"name": row.name},
    )
    db.commit()
    return row


def rename_tag(db: Session, tag_id: str, *, name: str, actor_user_id: str) -> Tag:
    row = db.get(Tag, tag_id)
    if row is None:
        raise ValueError("Tag non trovato")
    clean_name = " ".join(name.split())
    if not 1 <= len(clean_name) <= 100:
        raise ValueError("Il nome del tag deve contenere da 1 a 100 caratteri")
    if db.scalar(select(Tag.id).where(Tag.id != row.id, func.lower(Tag.name) == clean_name.casefold())):
        raise ValueError("Tag già presente")
    row.name = clean_name
    record_audit(db, actor_user_id=actor_user_id, action="tag.renamed", entity_type="tag", entity_id=row.id)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ValueError("Tag già presente") from exc
    return row


def set_tag_active(db: Session, tag_id: str, *, active: bool, actor_user_id: str) -> Tag:
    row = db.get(Tag, tag_id)
    if row is None:
        raise ValueError("Tag non trovato")
    if row.is_active != active:
        row.is_active = active
        record_audit(db, actor_user_id=actor_user_id, action="tag.activated" if active else "tag.archived",
                     entity_type="tag", entity_id=row.id)
        db.commit()
    return row
