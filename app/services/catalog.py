from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Assignment, AssignmentStatus, CopyKind, Person, Territory, TerritoryCopy
from app.services.audit import record_audit
from app.services.territory_zones import default_zone


def normalize_name(value: str) -> str:
    return " ".join(value.casefold().split())


def create_person(db: Session, display_name: str, notes: str | None, actor_user_id: str | None) -> Person:
    name = " ".join(display_name.split())
    if not name:
        raise ValueError("Nome obbligatorio")
    normalized = normalize_name(name)
    existing = db.scalar(select(Person).where(Person.normalized_name == normalized, Person.is_active.is_(True)))
    if existing:
        raise ValueError("Persona già presente")
    person = Person(display_name=name, normalized_name=normalized, notes=notes)
    db.add(person)
    db.flush()
    record_audit(
        db,
        actor_user_id=actor_user_id,
        action="person.created",
        entity_type="person",
        entity_id=person.id,
        payload={"display_name": name},
    )
    db.commit()
    return person


def create_territory(db: Session, number: int, title: str | None, actor_user_id: str | None) -> Territory:
    if db.scalar(select(Territory).where(Territory.number == number)):
        raise ValueError("Numero territorio già presente")
    zone = default_zone(db)
    territory = Territory(number=number, title=title, zone_id=zone.id)
    territory.copies = [
        TerritoryCopy(kind=CopyKind.physical),
        TerritoryCopy(kind=CopyKind.digital),
    ]
    db.add(territory)
    db.flush()
    record_audit(
        db,
        actor_user_id=actor_user_id,
        action="territory.created",
        entity_type="territory",
        entity_id=territory.id,
        payload={"number": number},
    )
    db.commit()
    return territory


def set_person_active(
    db: Session,
    *,
    person_id: str,
    active: bool,
    actor_user_id: str | None,
) -> Person:
    person = db.get(Person, person_id)
    if not person:
        raise ValueError("Persona non trovata")
    if not active:
        open_count = db.scalar(
            select(func.count())
            .select_from(Assignment)
            .where(Assignment.person_id == person.id, Assignment.status == AssignmentStatus.open)
        ) or 0
        if open_count:
            raise ValueError("La persona ha territori ancora fuori: registrarne prima il rientro")
    person.is_active = active
    record_audit(
        db,
        actor_user_id=actor_user_id,
        action="person.activated" if active else "person.deactivated",
        entity_type="person",
        entity_id=person.id,
        payload={"display_name": person.display_name},
    )
    db.commit()
    return person
