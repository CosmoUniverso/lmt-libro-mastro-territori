from __future__ import annotations

import hashlib
import json

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, selectinload

from app.models import Territory, TerritoryBook, TerritoryZone
from app.services.audit import record_audit
from app.services.territory_history import capture_territories, record_reversible_operation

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


def matching_territories(
    db: Session, *, book: TerritoryBook, first: int | None, last: int | None, source_zone: str,
    ids: list[str] | None = None,
) -> list[Territory]:
    if any(value is not None and value < 1 for value in (first, last)) or (
        first is not None and last is not None and first > last
    ):
        raise ValueError("Intervallo di numeri non valido")
    stmt = select(Territory).where(Territory.book == book, Territory.is_active.is_(True))
    if first is not None:
        stmt = stmt.where(Territory.number >= first)
    if last is not None:
        stmt = stmt.where(Territory.number <= last)
    if source_zone:
        stmt = stmt.where(Territory.zone_id == source_zone)
    if ids is not None:
        stmt = stmt.where(Territory.id.in_(ids))
    return list(db.scalars(stmt.options(selectinload(Territory.zone)).order_by(Territory.number, Territory.id)
                           .execution_options(populate_existing=True)).all())


def zone_batch_revision(rows: list[Territory], zone: TerritoryZone) -> str:
    fields = [zone.id, zone.name, [[row.id, row.number, row.zone_id] for row in rows]]
    return hashlib.sha256(json.dumps(fields).encode()).hexdigest()


def assign_zone_batch(db: Session, *, zone_id: str, expected: str, actor_user_id: str, criteria: dict) -> int:
    if db.get_bind().dialect.name == "sqlite":
        db.execute(update(TerritoryZone).where(TerritoryZone.id == zone_id).values(id=TerritoryZone.id))
    zone = db.scalar(select(TerritoryZone).where(TerritoryZone.id == zone_id)
                     .with_for_update().execution_options(populate_existing=True))
    if not zone or not zone.is_active:
        raise ValueError("La nuova zona non è attiva")
    rows = matching_territories(db, **criteria)
    ids = [row.id for row in rows]
    if ids:
        db.scalars(select(Territory.id).where(Territory.id.in_(ids)).order_by(Territory.id).with_for_update()).all()
    rows = matching_territories(db, **criteria)
    if [row.id for row in rows] != ids or not rows or zone_batch_revision(rows, zone) != expected:
        raise ValueError("La selezione o le zone sono cambiate. Prepara una nuova anteprima")
    changes = [row for row in rows if row.zone_id != zone_id]
    for row in changes:
        previous = row.zone_id
        row.zone = zone
        record_audit(db, actor_user_id=actor_user_id, action="territory.zone_changed", entity_type="territory",
                     entity_id=row.id, payload={"previous_zone_id": previous, "zone_id": zone_id, "batch": True})
        record_reversible_operation(
            db, root_territory_id=row.id, label=f"Cambio zona: {zone.name}",
            before={"scope": "zone", "territories": [{"id": row.id, "zone_id": previous}]},
            after={"scope": "zone", "territories": [{"id": row.id, "zone_id": zone_id}]}, actor_user_id=actor_user_id,
        )
    db.commit()
    return len(changes)


def assign_territory_zone(
    db: Session,
    *,
    territory_id: str,
    zone_id: str,
    actor_user_id: str | None,
    commit: bool = True,
) -> Territory:
    territory = db.get(Territory, territory_id)
    zone = db.get(TerritoryZone, zone_id)
    if not territory:
        raise ValueError("Territorio non trovato")
    if not zone or not zone.is_active:
        raise ValueError("Zona non trovata o archiviata")
    before_history = capture_territories(db, [territory.id], include_addresses=True)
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
    after_history = capture_territories(db, [territory.id], include_addresses=True)
    record_reversible_operation(
        db, root_territory_id=territory.id, label=f"Cambio zona: {zone.name}",
        before=before_history, after=after_history, actor_user_id=actor_user_id,
    )
    if commit:
        db.commit()
    return territory
