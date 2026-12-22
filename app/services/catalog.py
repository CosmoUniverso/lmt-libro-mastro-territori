from hashlib import sha256
import json

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models import Assignment, AssignmentStatus, CopyKind, Person, Territory, TerritoryBook, TerritoryCopy
from app.services.audit import record_audit
from app.services.territory_zones import default_zone


class PersonConflict(ValueError):
    pass


def person_revision(person: Person) -> str:
    fields = [person.id, person.display_name, person.notes, person.is_active]
    return sha256(json.dumps(fields, ensure_ascii=False).encode()).hexdigest()


def territory_revision(territory: Territory) -> str:
    fields = [territory.id, territory.book.value, territory.number, territory.title, territory.notes,
              territory.is_active, territory.is_special, territory.zone_id, territory.manual_overrides]
    return sha256(json.dumps(fields, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def _check_revision(person: Person, expected: str | None) -> None:
    if expected is not None and expected != person_revision(person):
        raise PersonConflict("Il nominativo è cambiato. Controlla i dati aggiornati prima di riprovare")


def normalize_name(value: str) -> str:
    return " ".join(value.casefold().split())


def _validated_person_name(display_name: str) -> tuple[str, str]:
    name = " ".join(display_name.split())
    if not name:
        raise ValueError("Nome obbligatorio")
    normalized = normalize_name(name)
    if len(name) > 200 or len(normalized) > 200:
        raise ValueError("Il nome può contenere al massimo 200 caratteri")
    return name, normalized


def lock_person(db: Session, person_id: str, *, shared: bool = True) -> Person | None:
    if db.get_bind().dialect.name == "sqlite" and not shared:
        db.execute(update(Person).where(Person.id == person_id).values(id=Person.id))
    return db.scalar(select(Person).where(Person.id == person_id).with_for_update(read=shared)
                     .execution_options(populate_existing=True))


def create_person(
    db: Session, display_name: str, notes: str | None, actor_user_id: str | None, *, allow_homonym: bool = False,
    commit: bool = True,
) -> Person:
    name, normalized = _validated_person_name(display_name)
    if notes and len(notes) > 4000:
        raise ValueError("Le note possono contenere al massimo 4.000 caratteri")
    existing = db.scalar(select(Person.id).where(Person.normalized_name == normalized, Person.is_active.is_(True)))
    if existing and not allow_homonym:
        raise ValueError("Nominativo già presente. Conferma l’omonimia solo se si tratta di una persona diversa.")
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
    if commit:
        db.commit()
    return person


def update_person(
    db: Session, person_id: str, *, display_name: str, notes: str, actor_user_id: str, allow_homonym: bool = False,
    expected: str | None = None, commit: bool = True,
) -> Person:
    person = lock_person(db, person_id, shared=False)
    if person is None:
        raise ValueError("Nominativo non trovato")
    _check_revision(person, expected)
    name, normalized = _validated_person_name(display_name)
    if normalized != person.normalized_name and not allow_homonym:
        existing = db.scalar(select(Person.id).where(
            Person.normalized_name == normalized, Person.is_active.is_(True), Person.id != person.id,
        ))
        if existing:
            raise ValueError("Nominativo già presente. Conferma l’omonimia solo per una persona diversa.")
    clean_notes = notes.strip() or None
    if clean_notes and len(clean_notes) > 4000:
        raise ValueError("Le note possono contenere al massimo 4.000 caratteri")
    fields = [field for field, value in (("display_name", name), ("notes", clean_notes))
              if getattr(person, field) != value]
    if fields:
        before = {field: getattr(person, field) for field in fields}
        person.display_name = name
        person.normalized_name = normalized
        person.notes = clean_notes
        record_audit(db, actor_user_id=actor_user_id, action="person.updated",
                     entity_type="person", entity_id=person.id,
                     payload={"fields": fields, "before": before, "after": {field: getattr(person, field) for field in fields}})
        if commit:
            db.commit()
    return person


def create_territory(
    db: Session,
    number: int,
    title: str | None,
    actor_user_id: str | None,
    book: str | TerritoryBook = TerritoryBook.ordinary,
) -> Territory:
    selected_book = book if isinstance(book, TerritoryBook) else TerritoryBook(book)
    if db.scalar(select(Territory).where(Territory.number == number, Territory.book == selected_book)):
        raise ValueError("Numero territorio già presente in questo libro mastro")
    zone = default_zone(db)
    territory = Territory(number=number, title=title, zone_id=zone.id, book=selected_book)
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
        payload={"number": number, "book": selected_book.value},
    )
    db.commit()
    return territory


def set_person_active(
    db: Session,
    *,
    person_id: str,
    active: bool,
    actor_user_id: str | None,
    expected: str | None = None,
    commit: bool = True,
) -> Person:
    person = lock_person(db, person_id, shared=False)
    if not person:
        raise ValueError("Persona non trovata")
    _check_revision(person, expected)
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
    if commit:
        db.commit()
    return person
