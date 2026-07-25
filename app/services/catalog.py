from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import CopyKind, Person, Territory, TerritoryCopy
from app.services.audit import record_audit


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
    territory = Territory(number=number, title=title)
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
