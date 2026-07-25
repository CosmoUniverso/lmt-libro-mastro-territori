from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Campaign, Tag
from app.services.audit import record_audit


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
