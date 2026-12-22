from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models import Assignment, AssignmentStatus, AuditEvent, Territory, TerritoryAddress, TerritoryZone, utcnow

_HISTORY_OPERATION = "territory.history.operation"
_HISTORY_UNDO = "territory.history.undo"
_HISTORY_REDO = "territory.history.redo"
_HISTORY_DISCARD = "territory.history.discard_redo"
_NON_REVERSIBLE_OVERRIDE_KEYS = {"map_reference"}
_HISTORY_EVENT_WINDOW = 400


class HistoryConflict(ValueError):
    """Raised when undo/redo would overwrite state changed by another operation."""


def _json_copy(value):
    return deepcopy(value)


def _address_snapshot(row: TerritoryAddress) -> dict:
    return {
        "id": row.id,
        "territory_id": row.territory_id,
        "generation_run_id": row.generation_run_id,
        "catalog_revision_id": row.catalog_revision_id,
        "source_key": row.source_key,
        "sequence": int(row.sequence),
        "zone": row.zone,
        "street": row.street,
        "civic": row.civic,
        "full_address": row.full_address,
        "families": int(row.families or 0),
        "has_porter": bool(row.has_porter),
        "notes": row.notes,
        "latitude": float(row.latitude) if row.latitude is not None else None,
        "longitude": float(row.longitude) if row.longitude is not None else None,
        "geocoding": row.geocoding,
    }


def _history_overrides(value: dict | None) -> dict:
    overrides = _json_copy(value or {})
    for key in _NON_REVERSIBLE_OVERRIDE_KEYS:
        overrides.pop(key, None)
    return overrides


def _merge_history_overrides(current: dict | None, snapshot: dict | None) -> dict:
    result = _json_copy(snapshot or {})
    current = current or {}
    for key in _NON_REVERSIBLE_OVERRIDE_KEYS:
        if key in current:
            result[key] = _json_copy(current[key])
    return result


def _territory_snapshot(row: Territory, *, include_addresses: bool) -> dict:
    result = {
        "id": row.id,
        "number": int(row.number),
        "zone_id": row.zone_id,
        "title": row.title,
        "is_active": bool(row.is_active),
        "is_special": bool(row.is_special),
        "notes": row.notes,
        "manual_overrides": _history_overrides(row.manual_overrides),
        "family_count": row.family_count,
        "address_count": row.address_count,
        "start_latitude": row.start_latitude,
        "start_longitude": row.start_longitude,
        "start_address": row.start_address,
        "start_source": row.start_source,
        "map_center_latitude": row.map_center_latitude,
        "map_center_longitude": row.map_center_longitude,
        "catalog_revision_id": row.catalog_revision_id,
    }
    if include_addresses:
        result["addresses"] = [
            _address_snapshot(item)
            for item in sorted(row.addresses, key=lambda item: (item.sequence, item.id))
        ]
    return result


def capture_territories(db: Session, territory_ids: list[str] | tuple[str, ...] | set[str], *, include_addresses: bool) -> dict:
    ids = sorted({str(value) for value in territory_ids})
    if not ids:
        return {"include_addresses": bool(include_addresses), "territories": []}
    statement = select(Territory).where(Territory.id.in_(ids)).order_by(Territory.id)
    if include_addresses:
        statement = statement.options(selectinload(Territory.addresses))
    rows = db.scalars(statement).all()
    if len(rows) != len(ids):
        raise ValueError("Uno o più territori della cronologia non esistono più.")
    return {
        "include_addresses": bool(include_addresses),
        "territories": [_territory_snapshot(row, include_addresses=include_addresses) for row in rows],
    }


def _history_events(db: Session, root_territory_id: str) -> list[AuditEvent]:
    # Keep page loads bounded even after years of edits. Audit rows remain immutable;
    # only the most recent history window is offered for interactive Undo/Redo.
    rows = db.scalars(
        select(AuditEvent)
        .where(
            AuditEvent.entity_type == "territory_history",
            AuditEvent.entity_id == root_territory_id,
            AuditEvent.action.in_((_HISTORY_OPERATION, _HISTORY_UNDO, _HISTORY_REDO, _HISTORY_DISCARD)),
        )
        .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
        .limit(_HISTORY_EVENT_WINDOW)
    ).all()
    return list(reversed(rows))


def _fold_history(events: list[AuditEvent]) -> tuple[list[AuditEvent], dict[str, str]]:
    operations: list[AuditEvent] = []
    state: dict[str, str] = {}
    for event in events:
        payload = event.payload or {}
        if event.action == _HISTORY_OPERATION:
            op_id = str(payload.get("operation_id") or "")
            if not op_id:
                continue
            operations.append(event)
            state[op_id] = "active"
        elif event.action == _HISTORY_UNDO:
            op_id = str(payload.get("operation_id") or "")
            if op_id in state and state[op_id] != "discarded":
                state[op_id] = "undone"
        elif event.action == _HISTORY_REDO:
            op_id = str(payload.get("operation_id") or "")
            if op_id in state and state[op_id] != "discarded":
                state[op_id] = "active"
        elif event.action == _HISTORY_DISCARD:
            for op_id in payload.get("operation_ids") or []:
                op_id = str(op_id)
                if op_id in state:
                    state[op_id] = "discarded"
    return operations, state


def history_status(db: Session, root_territory_id: str) -> dict:
    operations, state = _fold_history(_history_events(db, root_territory_id))
    undo_event = None
    redo_event = None
    for event in reversed(operations):
        op_id = str((event.payload or {}).get("operation_id") or "")
        if state.get(op_id) == "active":
            undo_event = event
            break
    for event in operations:
        op_id = str((event.payload or {}).get("operation_id") or "")
        if state.get(op_id) == "undone":
            redo_event = event
            break
    return {
        "can_undo": undo_event is not None,
        "can_redo": redo_event is not None,
        "undo_label": ((undo_event.payload or {}).get("label") if undo_event else None),
        "redo_label": ((redo_event.payload or {}).get("label") if redo_event else None),
    }



def _next_history_created_at(db: Session, root_territory_id: str) -> datetime:
    """Allocate an ordered timestamp even if the OS clock has coarse resolution.

    SQL ordering by (created_at, random UUID id) is not causal when timestamps
    collide. This matters on Windows when Undo follows the original operation
    within the same clock tick. The high-water mark is scoped to the root.
    """
    latest = db.scalar(
        select(func.max(AuditEvent.created_at)).where(
            AuditEvent.entity_type == "territory_history",
            AuditEvent.entity_id == root_territory_id,
        )
    )
    current = utcnow()
    if latest is not None:
        # SQLite often reads timezone-aware columns as naive datetimes.
        if latest.tzinfo is None:
            latest = latest.replace(tzinfo=timezone.utc)
        else:
            latest = latest.astimezone(timezone.utc)
        current = max(current, latest + timedelta(microseconds=1))
    return current


def record_reversible_operation(
    db: Session,
    *,
    root_territory_id: str,
    label: str,
    before: dict,
    after: dict,
    actor_user_id: str | None,
) -> str | None:
    if before == after:
        return None
    events = _history_events(db, root_territory_id)
    operations, state = _fold_history(events)
    undone = [
        str((event.payload or {}).get("operation_id"))
        for event in operations
        if state.get(str((event.payload or {}).get("operation_id"))) == "undone"
    ]
    history_time = _next_history_created_at(db, root_territory_id)
    if undone:
        db.add(
            AuditEvent(
                actor_user_id=actor_user_id,
                action=_HISTORY_DISCARD,
                entity_type="territory_history",
                entity_id=root_territory_id,
                payload={"operation_ids": undone},
                created_at=history_time,
            )
        )
        history_time += timedelta(microseconds=1)
    operation_id = str(uuid4())
    db.add(
        AuditEvent(
            actor_user_id=actor_user_id,
            action=_HISTORY_OPERATION,
            entity_type="territory_history",
            entity_id=root_territory_id,
            payload={
                "operation_id": operation_id,
                "label": str(label)[:180],
                "before": _json_copy(before),
                "after": _json_copy(after),
            },
            created_at=history_time,
        )
    )
    return operation_id


def _restore_numbers(db: Session, snapshot: dict) -> None:
    data = list(snapshot.get("territories") or [])
    ids = [str(item["id"]) for item in data]
    rows = {row.id: row for row in db.scalars(select(Territory).where(Territory.id.in_(ids))).all()}
    if len(rows) != len(ids):
        raise HistoryConflict("Impossibile ripristinare la rinumerazione: un territorio non esiste più.")

    target_numbers = [int(item["number"]) for item in data]
    if len(target_numbers) != len(set(target_numbers)):
        raise HistoryConflict("Lo snapshot della rinumerazione contiene numeri duplicati.")
    books = {rows[item_id].book for item_id in ids}
    if len(books) != 1:
        raise HistoryConflict("La rinumerazione storica attraversa libri mastri diversi.")
    book = next(iter(books))
    occupied = {
        int(row.number)
        for row in db.scalars(select(Territory).where(Territory.book == book, ~Territory.id.in_(ids))).all()
    }
    if any(number in occupied for number in target_numbers):
        raise HistoryConflict("Undo/Redo bloccato: uno dei numeri è stato occupato da una modifica successiva.")

    floor = max([abs(int(row.number)) for row in rows.values()] + target_numbers + [1]) + 1000
    for index, item in enumerate(data, start=1):
        row = rows[str(item["id"])]
        row.number = -(floor + index)
    db.flush()
    for item in data:
        row = rows[str(item["id"])]
        row.number = int(item["number"])
        row.manual_overrides = _merge_history_overrides(row.manual_overrides, item.get("manual_overrides") or {})
    db.flush()


def _restore_full(db: Session, snapshot: dict) -> None:
    data = list(snapshot.get("territories") or [])
    ids = [str(item["id"]) for item in data]
    rows = {
        row.id: row
        for row in db.scalars(
            select(Territory).options(selectinload(Territory.addresses)).where(Territory.id.in_(ids))
        ).all()
    }
    if len(rows) != len(ids):
        raise HistoryConflict("Impossibile ripristinare: un territorio non esiste più.")

    # Number is normally unchanged in a full snapshot, but restore defensively using a two-phase update.
    current_numbers = {row.id: int(row.number) for row in rows.values()}
    target_numbers = {str(item["id"]): int(item["number"]) for item in data}
    if current_numbers != target_numbers:
        books = {rows[item_id].book for item_id in ids}
        if len(books) != 1:
            raise HistoryConflict("Undo/Redo non può attraversare libri mastri diversi.")
        book = next(iter(books))
        occupied = {
            int(row.number)
            for row in db.scalars(select(Territory).where(Territory.book == book, ~Territory.id.in_(ids))).all()
        }
        if any(number in occupied for number in target_numbers.values()):
            raise HistoryConflict("Undo/Redo bloccato: un numero territorio è stato occupato nel frattempo.")
        floor = max([abs(value) for value in current_numbers.values()] + list(target_numbers.values()) + [1]) + 1000
        for index, row in enumerate(rows.values(), start=1):
            row.number = -(floor + index)
        db.flush()
        for item_id, number in target_numbers.items():
            rows[item_id].number = number
        db.flush()

    target_addresses = {
        str(address["id"]): dict(address)
        for item in data
        for address in (item.get("addresses") or [])
    }
    current_addresses = {
        address.id: address
        for row in rows.values()
        for address in list(row.addresses)
    }

    # Remove rows that should not exist in the target snapshot. Put retained rows on
    # temporary negative sequence numbers first to avoid (territory_id, sequence)
    # collisions while rows are moved between territories.
    temp_index = 1
    for address_id, address in current_addresses.items():
        if address_id not in target_addresses:
            db.delete(address)
        else:
            address.sequence = -1000000 - temp_index
            temp_index += 1
    db.flush()

    for address_id, payload in target_addresses.items():
        address = current_addresses.get(address_id)
        if address is None:
            address = TerritoryAddress(id=address_id)
            db.add(address)
        address.territory_id = str(payload["territory_id"])
        address.generation_run_id = payload.get("generation_run_id")
        address.catalog_revision_id = payload.get("catalog_revision_id")
        address.source_key = str(payload["source_key"])
        address.sequence = int(payload["sequence"])
        address.zone = payload.get("zone")
        address.street = payload.get("street")
        address.civic = payload.get("civic")
        address.full_address = str(payload["full_address"])
        address.families = int(payload.get("families") or 0)
        address.has_porter = bool(payload.get("has_porter"))
        address.notes = payload.get("notes")
        address.latitude = float(payload["latitude"])
        address.longitude = float(payload["longitude"])
        address.geocoding = payload.get("geocoding")
    db.flush()

    for item in data:
        row = rows[str(item["id"])]
        row.zone_id = item["zone_id"]
        row.title = item.get("title")
        row.is_active = bool(item.get("is_active"))
        row.is_special = bool(item.get("is_special"))
        row.notes = item.get("notes")
        row.manual_overrides = _merge_history_overrides(row.manual_overrides, item.get("manual_overrides") or {})
        row.family_count = item.get("family_count")
        row.address_count = item.get("address_count")
        row.start_latitude = item.get("start_latitude")
        row.start_longitude = item.get("start_longitude")
        row.start_address = item.get("start_address")
        row.start_source = item.get("start_source")
        row.map_center_latitude = item.get("map_center_latitude")
        row.map_center_longitude = item.get("map_center_longitude")
        row.catalog_revision_id = item.get("catalog_revision_id")
    db.flush()
    # Refresh relationship collections so an immediate Redo compares against the
    # actual restored database state rather than stale identity-map collections.
    for row in rows.values():
        db.expire(row, ["addresses"])


def _validate_full_restore_domain(db: Session, snapshot: dict) -> None:
    for item in snapshot.get("territories") or []:
        territory_id = str(item["id"])
        if not bool(item.get("is_active", True)):
            open_count = db.scalar(
                select(func.count()).select_from(Assignment).where(
                    Assignment.territory_id == territory_id,
                    Assignment.status == AssignmentStatus.open,
                )
            ) or 0
            if open_count:
                raise HistoryConflict(
                    "Undo/Redo bloccato: il ripristino archivierebbe un territorio con un'assegnazione aperta."
                )
        zone_id = item.get("zone_id")
        if zone_id:
            zone = db.get(TerritoryZone, zone_id)
            if zone is None or not zone.is_active:
                raise HistoryConflict(
                    "Undo/Redo bloccato: la zona richiesta dallo snapshot non esiste più o è archiviata."
                )


def _restore_snapshot(db: Session, snapshot: dict) -> None:
    if snapshot.get("scope") == "zone":
        for item in snapshot["territories"]:
            row = db.get(Territory, item["id"])
            zone = db.get(TerritoryZone, item["zone_id"])
            if not row or not zone or not zone.is_active:
                raise HistoryConflict("La zona da ripristinare non è più attiva")
            row.zone = zone
        db.flush()
    elif bool(snapshot.get("include_addresses")):
        _validate_full_restore_domain(db, snapshot)
        _restore_full(db, snapshot)
    else:
        _restore_numbers(db, snapshot)


def _candidate(db: Session, root_territory_id: str, *, redo: bool) -> AuditEvent | None:
    operations, state = _fold_history(_history_events(db, root_territory_id))
    if redo:
        for event in operations:
            op_id = str((event.payload or {}).get("operation_id") or "")
            if state.get(op_id) == "undone":
                return event
        return None
    for event in reversed(operations):
        op_id = str((event.payload or {}).get("operation_id") or "")
        if state.get(op_id) == "active":
            return event
    return None


def _current_for_snapshot(db: Session, snapshot: dict) -> dict:
    ids = [str(item["id"]) for item in snapshot.get("territories") or []]
    if snapshot.get("scope") == "zone":
        rows = db.execute(select(Territory.id, Territory.zone_id).where(Territory.id.in_(ids)).order_by(Territory.id))
        return {"scope": "zone", "territories": [{"id": row.id, "zone_id": row.zone_id} for row in rows]}
    return capture_territories(db, ids, include_addresses=bool(snapshot.get("include_addresses")))


def undo_last(db: Session, root_territory_id: str, *, actor_user_id: str | None) -> str:
    event = _candidate(db, root_territory_id, redo=False)
    if event is None:
        raise ValueError("Nessuna modifica disponibile da annullare.")
    payload = event.payload or {}
    before = payload.get("before") or {}
    after = payload.get("after") or {}
    if _current_for_snapshot(db, after) != after:
        raise HistoryConflict("Undo bloccato: il territorio è cambiato dopo questa operazione. Annulla prima le modifiche più recenti coinvolte.")
    _restore_snapshot(db, before)
    db.add(
        AuditEvent(
            actor_user_id=actor_user_id,
            action=_HISTORY_UNDO,
            entity_type="territory_history",
            entity_id=root_territory_id,
            payload={"operation_id": payload.get("operation_id"), "label": payload.get("label")},
            created_at=_next_history_created_at(db, root_territory_id),
        )
    )
    db.commit()
    return str(payload.get("label") or "modifica")


def redo_last(db: Session, root_territory_id: str, *, actor_user_id: str | None) -> str:
    event = _candidate(db, root_territory_id, redo=True)
    if event is None:
        raise ValueError("Nessuna modifica disponibile da ripetere.")
    payload = event.payload or {}
    before = payload.get("before") or {}
    after = payload.get("after") or {}
    if _current_for_snapshot(db, before) != before:
        raise HistoryConflict("Redo bloccato: lo stato corrente non coincide più con il punto di annullamento.")
    _restore_snapshot(db, after)
    db.add(
        AuditEvent(
            actor_user_id=actor_user_id,
            action=_HISTORY_REDO,
            entity_type="territory_history",
            entity_id=root_territory_id,
            payload={"operation_id": payload.get("operation_id"), "label": payload.get("label")},
            created_at=_next_history_created_at(db, root_territory_id),
        )
    )
    db.commit()
    return str(payload.get("label") or "modifica")
