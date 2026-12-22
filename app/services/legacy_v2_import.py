"""Importazione esplicita, transazionale e ripetibile del registro LMT V2.

Il file originale contiene dati personali: non viene mai copiato in data/ né
riprodotto negli audit, nelle anteprime o nei messaggi di errore.
"""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from difflib import SequenceMatcher
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import (
    Assignment, AssignmentCopy, AssignmentStatus, CopyKind, LegacyV2ImportedRow,
    Person, Territory, TerritoryBook, TerritoryCopy, LegacyV2SuppressedRow,
)
from app.services.audit import record_audit
from app.services.movement_integrity import lock_territories
from app.services.assignments import lock_copies
from app.services.catalog import normalize_name

SOURCE_SYSTEM = "lmt.simple_register.v1"
MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_ROWS = 20_000


class V2ImportError(ValueError):
    pass


@dataclass(frozen=True)
class V2Row:
    row_id: str
    territory_number: int
    person_name: str
    book: TerritoryBook
    issued_on: date
    returned_on: date | None
    fingerprint: str
    baseline_sha256: str

    @property
    def key(self) -> tuple[str, int]:
        return self.book.value, self.territory_number


@dataclass
class V2Issue:
    code: str
    territory_number: int | None = None
    book: str | None = None
    row_id: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "territory_number": self.territory_number,
                "book": self.book}


@dataclass
class V2Plan:
    total: int
    to_import: int = 0
    already_imported: int = 0
    to_update: int = 0
    suppressed: int = 0
    file_sha256: str = ""
    issues: list[V2Issue] = field(default_factory=list)
    warnings: list[V2Issue] = field(default_factory=list)
    rows: list[V2Row] = field(default_factory=list, repr=False)
    update_rows: list[V2Row] = field(default_factory=list, repr=False)

    @property
    def ready(self) -> bool:
        return not self.issues

    def summary(self) -> dict[str, Any]:
        # Mai inserire in questo output nomi, note o credenziali.
        return {
            "schema": SOURCE_SYSTEM, "rows": self.total, "to_import": self.to_import,
            "already_imported": self.already_imported, "to_update": self.to_update, "suppressed": self.suppressed, "ready": self.ready,
            "file_sha256": self.file_sha256,
            "issues": [i.as_dict() for i in self.issues],
            "warnings": [i.as_dict() for i in self.warnings],
        }


def _iso_day(value: Any, *, required: bool) -> date | None:
    if value is None and not required:
        return None
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise V2ImportError("Formato data non valido: richiesto YYYY-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise V2ImportError("Data di calendario non valida") from exc


def parse_v2_register(raw: bytes) -> V2Plan:
    if len(raw) > MAX_FILE_BYTES:
        raise V2ImportError("Esportazione V2 oltre il limite di 8 MiB")
    try:
        payload = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, UnicodeError) as exc:
        raise V2ImportError("JSON V2 non valido") from exc
    if not isinstance(payload, dict) or payload.get("schema") != SOURCE_SYSTEM:
        raise V2ImportError("Schema JSON non riconosciuto: atteso lmt.simple_register.v1")
    values = payload.get("records")
    if not isinstance(values, list) or len(values) > MAX_ROWS:
        raise V2ImportError("records deve essere una lista di massimo 20.000 righe")
    if not values:
        raise V2ImportError("Nessuna registrazione presente")
    plan = V2Plan(total=len(values), file_sha256=hashlib.sha256(raw).hexdigest())
    seen_ids: set[str] = set()
    for item in values:
        number = item.get("territory_number") if isinstance(item, dict) else None
        book = item.get("book") if isinstance(item, dict) else None
        row_id = item.get("row_id") if isinstance(item, dict) else None
        issue = V2Issue("invalid_record", number if type(number) is int else None,
                        book if isinstance(book, str) else None,
                        row_id if isinstance(row_id, str) else None)
        try:
            if not isinstance(item, dict):
                raise V2ImportError("Non è un oggetto")
            rid = str(uuid.UUID(str(row_id)))
            if rid != row_id:
                raise V2ImportError("Identificatore riga non canonico")
            if rid in seen_ids:
                plan.issues.append(V2Issue("duplicate_row_id", number, str(book), rid))
                continue
            seen_ids.add(rid)
            if type(number) is not int or not (1 <= number <= 1_000_000):
                raise V2ImportError("Numero territorio fuori intervallo")
            selected_book = TerritoryBook(str(book))
            name = item.get("person_name")
            if not isinstance(name, str):
                raise V2ImportError("Nominativo non valido")
            name = " ".join(name.split())
            if not name or len(name) > 200:
                raise V2ImportError("Lunghezza nominativo non valida")
            issued = _iso_day(item.get("issued_on"), required=True)
            returned = _iso_day(item.get("returned_on"), required=False)
            if returned and returned < issued:
                plan.issues.append(V2Issue("return_before_issue", number, selected_book.value, rid))
                continue
            canonical = {
                "book": selected_book.value, "territory_number": number,
                "person_name": name, "issued_on": issued.isoformat(),
                "returned_on": returned.isoformat() if returned else None,
            }
            fingerprint = hashlib.sha256(
                json.dumps(canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
            ).hexdigest()
            baseline = dict(canonical)
            baseline.pop("returned_on")
            baseline_hash = hashlib.sha256(
                json.dumps(baseline, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
            ).hexdigest()
            plan.rows.append(V2Row(rid, number, name, selected_book, issued, returned, fingerprint, baseline_hash))
        except (V2ImportError, ValueError, TypeError):
            plan.issues.append(issue)
    return plan


def _overlap(start_a: date, end_a: date | None, start_b: date, end_b: date | None) -> bool:
    # Solo precisione giornaliera nella sorgente: estremi inclusi, niente falsa
    # supposizione sull'ora di un rientro e di una nuova uscita lo stesso giorno.
    return (end_a is None or start_b <= end_a) and (end_b is None or start_a <= end_b)


def preview_v2_register(
    raw: bytes, *, db: Session | None = None, copy_kind: CopyKind | None = None,
    name_map: dict[str, str] | None = None, accept_name_variants: bool = False,
    archive_missing_closed: bool = False, create_missing_open: bool = False,
) -> V2Plan:
    plan = parse_v2_register(raw)
    names_seen: dict[str, str] = {}
    normalized_mapping: dict[str, str] = {}
    if name_map:
        for alias, target in name_map.items():
            if not isinstance(alias, str) or not isinstance(target, str) or not target.strip() or len(target.strip()) > 200:
                raise V2ImportError("Mappa nominativi non valida")
            normalized_mapping[normalize_name(alias)] = " ".join(target.split())
    # Le righe eliminate/escluse dall'admin non devono ricreare falsi
    # conflitti nello storico quando viene caricato un export V2 completo.
    ignored_ids = set()
    if db is not None:
        ignored_ids = set(db.scalars(select(LegacyV2SuppressedRow.source_row_id).where(
            LegacyV2SuppressedRow.source_system == SOURCE_SYSTEM)).all())
    by_territory: dict[tuple[str, int], list[V2Row]] = defaultdict(list)
    for row in plan.rows:
        if row.row_id in ignored_ids:
            continue
        by_territory[row.key].append(row)
        actual_name = normalized_mapping.get(normalize_name(row.person_name), row.person_name)
        canonical = normalize_name(actual_name)
        for known, example in names_seen.items():
            if known == canonical:
                continue
            score = SequenceMatcher(None, known, canonical).ratio()
            if score >= 0.90:
                plan.warnings.append(V2Issue("possible_name_variant", row.territory_number,
                                             row.book.value, row.row_id))
                if not accept_name_variants:
                    plan.issues.append(V2Issue("name_variant_requires_acknowledgement",
                                               row.territory_number, row.book.value, row.row_id))
                break
        names_seen[canonical] = actual_name

    for (_book, _number), rows in by_territory.items():
        ordered = sorted(rows, key=lambda x: (x.issued_on, x.row_id))
        for idx, current in enumerate(ordered):
            for previous in ordered[:idx]:
                if _overlap(current.issued_on, current.returned_on,
                            previous.issued_on, previous.returned_on):
                    plan.issues.append(V2Issue("overlapping_source_rows",
                                               current.territory_number, current.book.value, current.row_id))
                    break

    if db is None:
        plan.to_import = len(plan.rows)
        return plan

    from sqlalchemy import inspect
    if not inspect(db.get_bind()).has_table("legacy_v2_imported_rows"):
        raise V2ImportError("Eseguire le migrazioni Alembic del registro V2 prima dell'importazione")
    if copy_kind is None:
        raise V2ImportError("Specificare esplicitamente physical oppure digital")
    registered = {obj.source_row_id: obj for obj in
                  db.scalars(select(LegacyV2ImportedRow).where(LegacyV2ImportedRow.source_system == SOURCE_SYSTEM))}
    suppressed_ids = set(db.scalars(select(LegacyV2SuppressedRow.source_row_id).where(
        LegacyV2SuppressedRow.source_system == SOURCE_SYSTEM)).all())
    territory_map = {(t.book.value, t.number): t for t in db.scalars(select(Territory))}
    copy_map = {(c.territory_id, c.kind): c for c in db.scalars(select(TerritoryCopy))}
    ambiguous_names = set(db.scalars(
        select(Person.normalized_name).group_by(Person.normalized_name).having(func.count() > 1)
    ))
    used: dict[str, list[tuple[date, date | None]]] = defaultdict(list)
    for assignment in db.scalars(select(Assignment).where(Assignment.status != AssignmentStatus.canceled)):
        if assignment.territory_id:
            start = assignment.checked_out_at
            end = assignment.completed_at
            def local_date(dt):
                if dt is None:
                    return None
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.astimezone(ZoneInfo(get_settings().app_timezone)).date()
            used[assignment.territory_id].append((local_date(start), local_date(end)))
    for row in plan.rows:
        if row.row_id in suppressed_ids:
            plan.suppressed += 1
            plan.warnings.append(V2Issue("excluded_by_admin", row.territory_number, row.book.value, row.row_id))
            continue
        previously = registered.get(row.row_id)
        if previously:
            if previously.manually_edited:
                if previously.source_fingerprint != row.fingerprint:
                    plan.issues.append(V2Issue("manual_edit_source_changed", row.territory_number, row.book.value, row.row_id))
                else:
                    plan.already_imported += 1
                    plan.warnings.append(V2Issue("manual_edit_preserved", row.territory_number, row.book.value, row.row_id))
                continue
            if previously.source_copy_kind != copy_kind.value:
                plan.issues.append(V2Issue("source_copy_kind_changed", row.territory_number,
                                           row.book.value, row.row_id))
                continue
            if previously.source_fingerprint == row.fingerprint:
                plan.already_imported += 1
            elif previously.source_baseline_sha256 == row.baseline_sha256 and row.returned_on is not None:
                previous_assignment = db.get(Assignment, previously.assignment_id)
                if previous_assignment is not None and previous_assignment.completed_at is None:
                    # La sorgente ha registrato un rientro dopo il primo export.
                    if row.returned_on < row.issued_on:
                        plan.issues.append(V2Issue("return_before_issue", row.territory_number, row.book.value, row.row_id))
                    else:
                        plan.to_update += 1
                        plan.update_rows.append(row)
                else:
                    plan.issues.append(V2Issue("source_row_modified", row.territory_number, row.book.value, row.row_id))
            else:
                plan.issues.append(V2Issue("source_row_modified", row.territory_number, row.book.value, row.row_id))
            continue
        name = normalized_mapping.get(normalize_name(row.person_name), row.person_name)
        if normalize_name(name) in ambiguous_names:
            plan.issues.append(V2Issue("ambiguous_person", row.territory_number, row.book.value, row.row_id))
            continue
        if copy_kind == CopyKind.digital and row.returned_on is None:
            plan.issues.append(V2Issue("digital_open_disabled", row.territory_number, row.book.value, row.row_id))
            continue
        territory = territory_map.get(row.key)
        if territory is None:
            if row.returned_on is not None and archive_missing_closed:
                plan.warnings.append(V2Issue("create_archived_historical_territory",
                                             row.territory_number, row.book.value, row.row_id))
                plan.to_import += 1
            elif row.returned_on is None and create_missing_open:
                plan.warnings.append(V2Issue("create_incomplete_active_territory",
                                             row.territory_number, row.book.value, row.row_id))
                plan.to_import += 1
            else:
                plan.issues.append(V2Issue("missing_territory", row.territory_number, row.book.value, row.row_id))
            continue
        copy = copy_map.get((territory.id, copy_kind))
        if copy is None:
            plan.issues.append(V2Issue("missing_territory_copy", row.territory_number, row.book.value, row.row_id))
            continue
        if any(_overlap(row.issued_on, row.returned_on, a, b) for a, b in used[territory.id]):
            plan.issues.append(V2Issue("existing_assignment_overlap", row.territory_number, row.book.value, row.row_id))
            continue
        plan.to_import += 1
    return plan


def _local_noon(day: date) -> datetime:
    # V2 conosce soltanto la data: mezzogiorno è una convenzione tecnica per
    # evitare passaggi UTC al giorno precedente, NON un orario reale di uscita.
    return datetime(day.year, day.month, day.day, 12, 0,
                    tzinfo=ZoneInfo(get_settings().app_timezone)).astimezone(timezone.utc)


def import_v2_register(
    db: Session, raw: bytes, *, copy_kind: CopyKind,
    actor_user_id: str | None, name_map: dict[str, str] | None = None,
    accept_name_variants: bool = False, archive_missing_closed: bool = False,
    create_missing_open: bool = False,
) -> V2Plan:
    plan = preview_v2_register(
        raw, db=db, copy_kind=copy_kind, name_map=name_map,
        accept_name_variants=accept_name_variants, archive_missing_closed=archive_missing_closed,
        create_missing_open=create_missing_open,
    )
    if not plan.ready:
        raise V2ImportError(
            "Importazione bloccata: " + ", ".join(sorted({item.code for item in plan.issues}))
        )
    target_keys = {row.key for row in plan.rows}
    existing_copies = [
        copy_id
        for copy_id, book, number in db.execute(
            select(TerritoryCopy.id, Territory.book, Territory.number).join(Territory)
            .where(TerritoryCopy.kind == copy_kind)
        )
        if (book.value, number) in target_keys
    ]
    existing_territories = [t.id for t in db.scalars(select(Territory)) if (t.book.value, t.number) in target_keys]
    if existing_territories:
        from app.services.assignments import get_assignment
        prior_ids = list(db.scalars(select(LegacyV2ImportedRow.assignment_id).where(
            LegacyV2ImportedRow.source_row_id.in_([row.row_id for row in plan.update_rows]))))
        for assignment_id in sorted(prior_ids):
            get_assignment(db, assignment_id, lock=True)
        lock_territories(db, existing_territories)
        lock_copies(db, existing_copies)
        plan = preview_v2_register(
            raw, db=db, copy_kind=copy_kind, name_map=name_map,
            accept_name_variants=accept_name_variants, archive_missing_closed=archive_missing_closed,
            create_missing_open=create_missing_open,
        )
        if not plan.ready:
            db.rollback()
            raise V2ImportError("Il registro è cambiato dopo l’anteprima. Esegui una nuova verifica")
    mapping = {normalize_name(key): " ".join(value.split()) for key, value in (name_map or {}).items()}
    prior = {item.source_row_id: item for item in db.scalars(select(LegacyV2ImportedRow).where(
        LegacyV2ImportedRow.source_system == SOURCE_SYSTEM)).all()}
    suppressed_ids = set(db.scalars(select(LegacyV2SuppressedRow.source_row_id).where(
        LegacyV2SuppressedRow.source_system == SOURCE_SYSTEM)).all())
    updates = {item.row_id for item in plan.update_rows}
    territories = {(t.book.value, t.number): t for t in db.scalars(select(Territory))}
    people: dict[str, list[Person]] = defaultdict(list)
    for person in db.scalars(select(Person)):
        people[person.normalized_name].append(person)
    # Il preflight avviene PRIMA di creare qualsiasi oggetto; un solo commit finale.
    created = 0
    try:
        for row in plan.rows:
            if row.row_id in suppressed_ids:
                continue
            if row.row_id in prior:
                if row.row_id in updates:
                    tracked = prior[row.row_id]
                    assignment = db.get(Assignment, tracked.assignment_id)
                    if assignment is None or assignment.completed_at is not None:
                        raise V2ImportError("Assegnazione importata non aggiornabile")
                    returned = _local_noon(row.returned_on)
                    links = db.scalars(select(AssignmentCopy).where(
                        AssignmentCopy.assignment_id == assignment.id)).all()
                    if len(links) != 1 or links[0].returned_at is not None:
                        raise V2ImportError("Stato delle copie non coerente con V2")
                    links[0].returned_at = returned
                    assignment.completed_at = returned
                    assignment.status = AssignmentStatus.completed
                    assignment.closed_by_user_id = actor_user_id
                    tracked.source_fingerprint = row.fingerprint
                continue
            territory = territories.get(row.key)
            if territory is None:
                if not ((archive_missing_closed and row.returned_on is not None) or
                        (create_missing_open and row.returned_on is None)):
                    raise V2ImportError("Territorio mancante al momento dell'importazione")
                from app.services.territory_zones import default_zone
                active = row.returned_on is None
                territory = Territory(number=row.territory_number, book=row.book,
                                      zone_id=default_zone(db).id,
                                      title="Registro V2: scheda da completare", is_active=active,
                                      quality="Cartina/indirizzi non disponibili")
                db.add(territory)
                db.flush()
                territory.copies = [
                    TerritoryCopy(kind=CopyKind.physical, is_active=active),
                    TerritoryCopy(kind=CopyKind.digital, is_active=active),
                ]
                db.flush()
                territories[row.key] = territory
            actual_name = mapping.get(normalize_name(row.person_name), row.person_name)
            key = normalize_name(actual_name)
            same_name = people[key]
            if len(same_name) > 1:
                raise V2ImportError("Nominativo ambiguo nel registro V2")
            if same_name:
                person = same_name[0]
            else:
                person = Person(display_name=actual_name, normalized_name=key)
                db.add(person)
                db.flush()
                same_name.append(person)
            copy = next((item for item in territory.copies if item.kind == copy_kind), None)
            if copy is None:
                copy = db.scalar(select(TerritoryCopy).where(
                    TerritoryCopy.territory_id == territory.id, TerritoryCopy.kind == copy_kind))
            if copy is None:
                raise V2ImportError("Copia non trovata")
            checked_out = _local_noon(row.issued_on)
            returned = _local_noon(row.returned_on) if row.returned_on else None
            assignment = Assignment(
                territory_id=territory.id, person_id=person.id, checked_out_at=checked_out,
                completed_at=returned, status=(AssignmentStatus.completed if returned else AssignmentStatus.open),
                created_by_user_id=actor_user_id,
            )
            db.add(assignment)
            db.flush()
            db.add(AssignmentCopy(assignment_id=assignment.id, copy_id=copy.id,
                                  checked_out_at=checked_out, returned_at=returned))
            db.add(LegacyV2ImportedRow(
                source_system=SOURCE_SYSTEM, source_row_id=row.row_id,
                source_fingerprint=row.fingerprint, source_baseline_sha256=row.baseline_sha256,
                source_copy_kind=copy_kind.value, assignment_id=assignment.id,
            ))
            created += 1
        if created or plan.to_update:
            record_audit(
                db, actor_user_id=actor_user_id,
                action="legacy_v2.imported", entity_type="legacy_v2_import",
                entity_id=None, payload={
                    "source_sha256": plan.file_sha256, "imported_count": created,
                    "updated_returns": plan.to_update, "copy_kind": copy_kind.value,
                    "archive_missing_closed": archive_missing_closed,
                    "create_missing_open": create_missing_open,
                },
            )
        db.commit()
        return plan
    except (Exception,):
        db.rollback()
        raise
