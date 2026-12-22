"""Gestione post-import del registro V2, riservata agli amministratori.

Le correzioni non cambiano l'identità dell'origine. Audit senza nominativi.
Le eliminazioni rimuovono il record personale dall'elenco operativo, ma
conservano una lapide tecnica per impedire la reimportazione involontaria.
"""
from __future__ import annotations

import uuid
from datetime import date
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import (
    Assignment, AssignmentCopy, AssignmentStatus, CopyKind, LegacyV2ImportedRow,
    LegacyV2SuppressedRow, Person, Territory, TerritoryBook, TerritoryCopy,
)
from app.services.audit import record_audit
from app.services.assignments import get_assignment, lock_copies
from app.services.catalog import normalize_name
from app.services.movement_integrity import lock_territories
from app.services.legacy_v2_import import SOURCE_SYSTEM, V2ImportError, _local_noon, _overlap
from app.timeutils import to_local


def _tracked(db: Session, row_id: str) -> tuple[LegacyV2ImportedRow, Assignment, AssignmentCopy]:
    try:
        rid = str(uuid.UUID(row_id))
        if rid != row_id:
            raise ValueError()
    except (ValueError, TypeError) as exc:
        raise V2ImportError("Identificatore origine non valido") from exc
    tracked = db.scalar(select(LegacyV2ImportedRow).where(
        LegacyV2ImportedRow.source_system == SOURCE_SYSTEM, LegacyV2ImportedRow.source_row_id == rid))
    if not tracked:
        raise V2ImportError("Registrazione V2 inesistente")
    assignment = db.get(Assignment, tracked.assignment_id)
    if not assignment:
        raise V2ImportError("Assegnazione collegata non trovata")
    links = db.scalars(select(AssignmentCopy).where(AssignmentCopy.assignment_id == assignment.id)).all()
    if len(links) != 1:
        raise V2ImportError("Registrazione non modificabile: copie associate non univoche")
    return tracked, assignment, links[0]


def list_imported(db: Session, *, book: TerritoryBook | None = None,
                  number: int | None = None, limit: int = 200, offset: int = 0):
    query = (select(LegacyV2ImportedRow, Assignment, Person, Territory, AssignmentCopy)
             .join(Assignment, LegacyV2ImportedRow.assignment_id == Assignment.id)
             .join(Person, Assignment.person_id == Person.id)
             .join(Territory, Assignment.territory_id == Territory.id)
             .join(AssignmentCopy, AssignmentCopy.assignment_id == Assignment.id))
    if book:
        query = query.where(Territory.book == book)
    if number is not None:
        query = query.where(Territory.number == number)
    return db.execute(query.order_by(Assignment.checked_out_at.desc(), Assignment.id)
                      .limit(min(max(limit, 1), 500)).offset(max(offset, 0))).all()


def list_suppressed(db: Session, *, limit: int = 100):
    return db.scalars(select(LegacyV2SuppressedRow).order_by(LegacyV2SuppressedRow.deleted_at.desc())
                      .limit(min(max(limit, 1), 500))).all()


def update_imported(db: Session, *, row_id: str, actor_user_id: str,
                    person_name: str, territory_number: int, book: TerritoryBook,
                    copy_kind: CopyKind, issued_on: date, returned_on: date | None,
                    reason: str, person_id: str | None = None) -> None:
    """Sostituisce i campi operativi, dopo verifica di sovrapposizione.

    Le date V2 hanno precisione giornaliera: non vengono inventate ore reali.
    """
    if not actor_user_id:
        raise V2ImportError("Amministratore richiesto")
    reason = reason.strip()
    if not 5 <= len(reason) <= 500:
        raise V2ImportError("Motivazione obbligatoria (5–500 caratteri)")
    name = " ".join(person_name.split())
    if not person_id and not 1 <= len(name) <= 200:
        raise V2ImportError("Nominativo non valido")
    if type(territory_number) is not int or territory_number < 1 or territory_number > 1_000_000:
        raise V2ImportError("Numero territorio non valido")
    if returned_on and returned_on < issued_on:
        raise V2ImportError("Rientro precedente all'uscita")
    tracked, assignment, link = _tracked(db, row_id)
    assignment = get_assignment(db, assignment.id, lock=True)
    territory = db.scalar(select(Territory).where(
        Territory.book == book, Territory.number == territory_number))
    if not territory:
        raise V2ImportError("Territorio non presente: importare o creare prima la scheda")
    copy = db.scalar(select(TerritoryCopy).where(
        TerritoryCopy.territory_id == territory.id, TerritoryCopy.kind == copy_kind))
    if not copy:
        raise V2ImportError("Copia richiesta inesistente")
    if copy_kind != link.copy.kind:
        raise V2ImportError("Il supporto registrato resta nello storico")
    lock_territories(db, [assignment.territory_id, territory.id])
    lock_copies(db, [link.copy_id, copy.id])
    for other in db.scalars(select(Assignment).where(
        Assignment.territory_id == territory.id, Assignment.id != assignment.id,
        Assignment.status != AssignmentStatus.canceled)):
        # Confronto per data (il registro sorgente non conosce orari reali).
        if _overlap(issued_on, returned_on,
                    to_local(other.checked_out_at).date(),
                    to_local(other.completed_at).date() if other.completed_at else None):
            raise V2ImportError("Conflitto con una diversa assegnazione dello stesso territorio")
    norm = normalize_name(name)
    person = db.get(Person, person_id) if person_id else assignment.person
    if person_id and person is None:
        raise V2ImportError("Nominativo selezionato non trovato")
    if not person_id and person.normalized_name != norm:
        candidates = db.scalars(select(Person).where(Person.normalized_name == norm).limit(2)).all()
        if len(candidates) > 1:
            raise V2ImportError("Nominativo ambiguo: più persone hanno lo stesso nome")
        person = next(iter(candidates), None)
    if person is None:
        person = Person(display_name=name, normalized_name=norm)
        db.add(person)
        db.flush()
    assignment.territory_id = territory.id
    assignment.person_id = person.id
    assignment.checked_out_at = _local_noon(issued_on)
    assignment.completed_at = _local_noon(returned_on) if returned_on else None
    assignment.status = AssignmentStatus.completed if returned_on else AssignmentStatus.open
    assignment.closed_by_user_id = actor_user_id if returned_on else None
    link.copy_id = copy.id
    link.checked_out_at = assignment.checked_out_at
    link.returned_at = assignment.completed_at
    tracked.manually_edited = True
    tracked.source_copy_kind = copy_kind.value
    record_audit(db, actor_user_id=actor_user_id, action="legacy_v2.manual_edit",
                 entity_type="legacy_v2_import", entity_id=tracked.id,
                 payload={"book": book.value, "territory_number": territory_number,
                          "reason": reason, "fields_changed": ["person", "territory", "book", "copy", "issued_on", "returned_on"]})
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise


def remove_imported(db: Session, *, row_id: str, actor_user_id: str, reason: str) -> None:
    if not actor_user_id:
        raise V2ImportError("Amministratore richiesto")
    if not 5 <= len(reason.strip()) <= 500:
        raise V2ImportError("Motivazione obbligatoria (5–500 caratteri)")
    tracked, assignment, _link = _tracked(db, row_id)
    territory = db.get(Territory, assignment.territory_id)
    suppression = LegacyV2SuppressedRow(source_system=SOURCE_SYSTEM,
                                        source_row_id=row_id, actor_user_id=actor_user_id)
    db.add(suppression)
    record_audit(db, actor_user_id=actor_user_id, action="legacy_v2.deleted",
                 entity_type="legacy_v2_import", entity_id=tracked.id,
                 payload={"book": territory.book.value if territory else None,
                          "territory_number": territory.number if territory else None,
                          "reason": reason, "restore_requires_original_json": True})
    db.delete(tracked)
    db.flush()
    db.delete(assignment)
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise


def allow_reimport(db: Session, *, row_id: str, actor_user_id: str, reason: str) -> None:
    if not actor_user_id:
        raise V2ImportError("Amministratore richiesto")
    if not 5 <= len(reason.strip()) <= 500:
        raise V2ImportError("Motivazione obbligatoria (5–500 caratteri)")
    suppression = db.scalar(select(LegacyV2SuppressedRow).where(
        LegacyV2SuppressedRow.source_system == SOURCE_SYSTEM,
        LegacyV2SuppressedRow.source_row_id == row_id))
    if suppression is None:
        raise V2ImportError("Registrazione non esclusa dall'importazione")
    record_audit(db, actor_user_id=actor_user_id, action="legacy_v2.reimport_enabled",
                 entity_type="legacy_v2_import", entity_id=suppression.id,
                 payload={"reason": reason})
    db.delete(suppression)
    db.commit()


def suppress_external_rows(db: Session, *, row_ids: list[str], actor_user_id: str) -> int:
    """Registra esclusioni esplicite senza importare dati personali della sorgente."""
    if not actor_user_id:
        raise V2ImportError("Amministratore richiesto")
    if len(row_ids) > 1000:
        raise V2ImportError("Troppi ID da escludere")
    seen = set()
    for row_id in row_ids:
        try:
            normalized = str(uuid.UUID(row_id))
        except (TypeError, ValueError) as exc:
            raise V2ImportError("Identificatore riga da escludere non valido") from exc
        if normalized != row_id:
            raise V2ImportError("Identificatore riga da escludere non canonico")
        seen.add(row_id)
    existing = set(db.scalars(select(LegacyV2SuppressedRow.source_row_id).where(
        LegacyV2SuppressedRow.source_system == SOURCE_SYSTEM)).all())
    imported = set(db.scalars(select(LegacyV2ImportedRow.source_row_id).where(
        LegacyV2ImportedRow.source_system == SOURCE_SYSTEM)).all())
    if seen & imported:
        raise V2ImportError("Impossibile escludere una registrazione già importata: usare Elimina")
    for rid in sorted(seen-existing):
        db.add(LegacyV2SuppressedRow(source_system=SOURCE_SYSTEM,
                                      source_row_id=rid, actor_user_id=actor_user_id))
    if seen-existing:
        record_audit(db, actor_user_id=actor_user_id, action="legacy_v2.rows_excluded",
                     entity_type="legacy_v2_import", entity_id=None,
                     payload={"count": len(seen-existing), "reason": "Explicit administrator selection"})
        db.commit()
    return len(seen-existing)
