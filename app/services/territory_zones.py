from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Territory, TerritoryZone
from app.services.audit import record_audit

DEFAULT_ZONE_NAME = "Zona da definire"
DEFAULT_TERRITORY_ZONES = (
    DEFAULT_ZONE_NAME,
    "Zona Centro",
    "Zona Barona",
    "Zona Gratosoglio",
)


def normalize_zone_name(value: str) -> str:
    return " ".join(value.casefold().split())


def clean_zone_name(value: str) -> str:
    clean = " ".join(value.split())
    if not clean:
        raise ValueError("Nome zona obbligatorio")
    if len(clean) > 120:
        raise ValueError("Il nome zona non può superare 120 caratteri")
    return clean


def get_zone_by_name(db: Session, name: str) -> TerritoryZone | None:
    normalized = normalize_zone_name(name)
    return db.scalar(select(TerritoryZone).where(TerritoryZone.normalized_name == normalized))


def ensure_zone(
    db: Session,
    *,
    name: str,
    actor_user_id: str | None = None,
    audit_creation: bool = False,
) -> TerritoryZone:
    clean = clean_zone_name(name)
    normalized = normalize_zone_name(clean)
    existing = db.scalar(select(TerritoryZone).where(TerritoryZone.normalized_name == normalized))
    if existing:
        if not existing.is_active:
            existing.is_active = True
        return existing
    zone = TerritoryZone(name=clean, normalized_name=normalized, is_active=True)
    db.add(zone)
    db.flush()
    if audit_creation:
        record_audit(
            db,
            actor_user_id=actor_user_id,
            action="territory_zone.created",
            entity_type="territory_zone",
            entity_id=zone.id,
            payload={"name": zone.name},
        )
    return zone


def seed_territory_zones(db: Session) -> None:
    for name in DEFAULT_TERRITORY_ZONES:
        ensure_zone(db, name=name)
    db.commit()


def default_zone(db: Session) -> TerritoryZone:
    return ensure_zone(db, name=DEFAULT_ZONE_NAME)


def create_zone(db: Session, *, name: str, actor_user_id: str | None) -> TerritoryZone:
    clean = clean_zone_name(name)
    normalized = normalize_zone_name(clean)
    if db.scalar(select(TerritoryZone.id).where(TerritoryZone.normalized_name == normalized)):
        raise ValueError("Zona già presente")
    zone = TerritoryZone(name=clean, normalized_name=normalized, is_active=True)
    db.add(zone)
    db.flush()
    record_audit(
        db,
        actor_user_id=actor_user_id,
        action="territory_zone.created",
        entity_type="territory_zone",
        entity_id=zone.id,
        payload={"name": zone.name},
    )
    db.commit()
    return zone


def update_zone(
    db: Session,
    *,
    zone_id: str,
    name: str | None,
    active: bool | None,
    actor_user_id: str | None,
) -> TerritoryZone:
    zone = db.get(TerritoryZone, zone_id)
    if not zone:
        raise ValueError("Zona non trovata")

    old_name = zone.name
    if name is not None:
        clean = clean_zone_name(name)
        normalized = normalize_zone_name(clean)
        duplicate = db.scalar(
            select(TerritoryZone.id).where(
                TerritoryZone.normalized_name == normalized,
                TerritoryZone.id != zone.id,
            )
        )
        if duplicate:
            raise ValueError("Esiste già una zona con questo nome")
        zone.name = clean
        zone.normalized_name = normalized

    if active is not None and active != zone.is_active:
        if not active:
            in_use = db.scalar(
                select(func.count()).select_from(Territory).where(Territory.zone_id == zone.id)
            ) or 0
            if in_use:
                raise ValueError("La zona è assegnata a territori: riassegnarli prima di archiviarla")
        zone.is_active = active

    record_audit(
        db,
        actor_user_id=actor_user_id,
        action="territory_zone.updated",
        entity_type="territory_zone",
        entity_id=zone.id,
        payload={
            "old_name": old_name,
            "name": zone.name,
            "active": zone.is_active,
        },
    )
    db.commit()
    return zone


def assign_territory_zone(
    db: Session,
    *,
    territory_id: str,
    zone_id: str,
    actor_user_id: str | None,
) -> Territory:
    territory = db.get(Territory, territory_id)
    zone = db.get(TerritoryZone, zone_id)
    if not territory:
        raise ValueError("Territorio non trovato")
    if not zone or not zone.is_active:
        raise ValueError("Zona non trovata o archiviata")
    previous_zone_id = territory.zone_id
    territory.zone_id = zone.id
    territory.zone = zone
    record_audit(
        db,
        actor_user_id=actor_user_id,
        action="territory.zone_changed",
        entity_type="territory",
        entity_id=territory.id,
        payload={
            "territory_number": territory.number,
            "previous_zone_id": previous_zone_id,
            "zone_id": zone.id,
            "zone_name": zone.name,
        },
    )
    db.commit()
    return territory
