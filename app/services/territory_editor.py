from __future__ import annotations

from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import Territory, TerritoryAddress
from app.services.audit import record_audit
from app.services.territory_history import capture_territories, record_reversible_operation


def _clean(value: str | None) -> str:
    return " ".join((value or "").split())


def _manual_source_key(prefix: str = "manual") -> str:
    return f"{prefix}-{uuid4().hex}"


def _fallback_coordinates(territory: Territory) -> tuple[float, float, str]:
    if territory.start_latitude is not None and territory.start_longitude is not None:
        return float(territory.start_latitude), float(territory.start_longitude), "manuale-centro-territorio"
    if territory.map_center_latitude is not None and territory.map_center_longitude is not None:
        return float(territory.map_center_latitude), float(territory.map_center_longitude), "manuale-centro-mappa"
    for row in sorted(territory.addresses, key=lambda item: item.sequence):
        if row.latitude is not None and row.longitude is not None:
            return float(row.latitude), float(row.longitude), "manuale-coordinate-ereditate"
    return 0.0, 0.0, "manuale-da-geocodificare"


def _row_payload(address: TerritoryAddress) -> dict:
    return {
        "source_key": address.source_key,
        "sequence": int(address.sequence),
        "zone": address.zone,
        "street": address.street,
        "civic": address.civic,
        "full_address": address.full_address,
        "families": int(address.families or 0),
        "has_porter": bool(address.has_porter),
        "notes": address.notes,
        "latitude": float(address.latitude) if address.latitude is not None else None,
        "longitude": float(address.longitude) if address.longitude is not None else None,
        "geocoding": address.geocoding,
    }


def _set_manual_address(territory: Territory, payload: dict) -> None:
    overrides = dict(territory.manual_overrides or {})
    manual = dict(overrides.get("manual_addresses") or {})
    manual[str(payload["source_key"])] = dict(payload)
    overrides["manual_addresses"] = manual
    territory.manual_overrides = overrides


def _remove_manual_address(territory: Territory, source_key: str) -> bool:
    overrides = dict(territory.manual_overrides or {})
    manual = dict(overrides.get("manual_addresses") or {})
    removed = manual.pop(source_key, None) is not None
    if manual:
        overrides["manual_addresses"] = manual
    else:
        overrides.pop("manual_addresses", None)
    address_overrides = dict(overrides.get("address_overrides") or {})
    address_overrides.pop(source_key, None)
    if address_overrides:
        overrides["address_overrides"] = address_overrides
    else:
        overrides.pop("address_overrides", None)
    territory.manual_overrides = overrides
    return removed


def _mark_source_deleted(territory: Territory, source_key: str) -> None:
    overrides = dict(territory.manual_overrides or {})
    deleted = list(overrides.get("deleted_address_source_keys") or [])
    if source_key not in deleted:
        deleted.append(source_key)
    overrides["deleted_address_source_keys"] = deleted
    address_overrides = dict(overrides.get("address_overrides") or {})
    address_overrides.pop(source_key, None)
    if address_overrides:
        overrides["address_overrides"] = address_overrides
    else:
        overrides.pop("address_overrides", None)
    territory.manual_overrides = overrides


def _sync_counts(territory: Territory) -> None:
    territory.address_count = len(territory.addresses)
    territory.family_count = sum(max(0, int(item.families or 0)) for item in territory.addresses)


def _compact_sequences(db: Session, territory: Territory) -> None:
    rows = sorted(territory.addresses, key=lambda row: (row.sequence, row.id))
    # Two phases avoid uq_territory_address_sequence collisions on PostgreSQL/SQLite.
    for index, row in enumerate(rows, start=1):
        row.sequence = -index
    db.flush()
    for index, row in enumerate(rows, start=1):
        row.sequence = index
        overrides = dict(territory.manual_overrides or {})
        manual = dict(overrides.get("manual_addresses") or {})
        if row.source_key in manual:
            payload = dict(manual[row.source_key])
            payload["sequence"] = index
            manual[row.source_key] = payload
            overrides["manual_addresses"] = manual
            territory.manual_overrides = overrides
    db.flush()


def add_territory_address(
    db: Session,
    territory_id: str,
    *,
    actor_user_id: str | None,
    zone: str | None,
    street: str | None,
    civic: str | None,
    full_address: str,
    families: int,
    notes: str | None,
    has_porter: bool,
) -> TerritoryAddress:
    territory = db.scalar(
        select(Territory).options(selectinload(Territory.addresses)).where(Territory.id == territory_id)
    )
    if not territory:
        raise ValueError("Territorio non trovato.")
    before_history = capture_territories(db, [territory.id], include_addresses=True)
    full = _clean(full_address)
    if not full:
        raise ValueError("L'indirizzo completo non può essere vuoto.")
    if families < 0:
        raise ValueError("Il numero di famiglie non può essere negativo.")
    latitude, longitude, geocoding = _fallback_coordinates(territory)
    sequence = max((item.sequence for item in territory.addresses), default=0) + 1
    address = TerritoryAddress(
        territory=territory,
        generation_run_id=None,
        catalog_revision_id=territory.catalog_revision_id,
        source_key=_manual_source_key(),
        sequence=sequence,
        zone=_clean(zone) or None,
        street=_clean(street) or None,
        civic=_clean(civic) or None,
        full_address=full[:500],
        families=families,
        has_porter=bool(has_porter),
        notes=(notes or "").strip() or None,
        latitude=latitude,
        longitude=longitude,
        geocoding=geocoding,
    )
    db.add(address)
    db.flush()
    _set_manual_address(territory, _row_payload(address))
    _sync_counts(territory)
    record_audit(
        db,
        actor_user_id=actor_user_id,
        action="territory.address.add",
        entity_type="territory_address",
        entity_id=address.id,
        payload={"territory_id": territory.id, "address": _row_payload(address)},
    )
    after_history = capture_territories(db, [territory.id], include_addresses=True)
    record_reversible_operation(
        db, root_territory_id=territory.id, label=f"Aggiunta indirizzo {address.sequence}",
        before=before_history, after=after_history, actor_user_id=actor_user_id,
    )
    db.commit()
    return address


def delete_territory_address(
    db: Session,
    territory_id: str,
    address_id: str,
    *,
    actor_user_id: str | None,
) -> None:
    territory = db.scalar(
        select(Territory).options(selectinload(Territory.addresses)).where(Territory.id == territory_id)
    )
    address = db.get(TerritoryAddress, address_id)
    if not territory or not address or address.territory_id != territory.id:
        raise ValueError("Riga indirizzo non trovata.")
    before_history = capture_territories(db, [territory.id], include_addresses=True)
    before = _row_payload(address)
    if not _remove_manual_address(territory, address.source_key):
        _mark_source_deleted(territory, address.source_key)
    db.delete(address)
    db.flush()
    db.refresh(territory)
    _compact_sequences(db, territory)
    _sync_counts(territory)
    record_audit(
        db,
        actor_user_id=actor_user_id,
        action="territory.address.delete",
        entity_type="territory_address",
        entity_id=address_id,
        payload={"territory_id": territory.id, "before": before},
    )
    after_history = capture_territories(db, [territory.id], include_addresses=True)
    record_reversible_operation(
        db, root_territory_id=territory.id, label=f"Eliminazione indirizzo {before['sequence']}",
        before=before_history, after=after_history, actor_user_id=actor_user_id,
    )
    db.commit()


def move_territory_address(
    db: Session,
    territory_id: str,
    address_id: str,
    *,
    target_number: int,
    actor_user_id: str | None,
) -> TerritoryAddress:
    if target_number < 1:
        raise ValueError("Il numero del territorio di destinazione deve essere positivo.")
    source = db.scalar(
        select(Territory).options(selectinload(Territory.addresses)).where(Territory.id == territory_id)
    )
    address = db.get(TerritoryAddress, address_id)
    if not source or not address or address.territory_id != source.id:
        raise ValueError("Riga indirizzo non trovata.")
    target = db.scalar(
        select(Territory)
        .options(selectinload(Territory.addresses))
        .where(Territory.book == source.book, Territory.number == target_number)
    )
    if not target:
        raise ValueError("Territorio di destinazione non trovato nello stesso libro mastro.")
    if target.id == source.id:
        raise ValueError("La riga è già in questo territorio.")

    before_history = capture_territories(db, [source.id, target.id], include_addresses=True)
    before = _row_payload(address)
    original_source_key = address.source_key
    source_was_manual = _remove_manual_address(source, original_source_key)
    if not source_was_manual:
        _mark_source_deleted(source, original_source_key)

    # A moved row becomes a stable manual row in the target. This survives later catalog imports.
    address.source_key = _manual_source_key("moved")
    address.territory = target
    address.catalog_revision_id = target.catalog_revision_id
    address.sequence = max((item.sequence for item in target.addresses), default=0) + 1
    address.generation_run_id = None
    db.flush()

    payload = _row_payload(address)
    payload["origin_territory_id"] = source.id
    payload["origin_source_key"] = original_source_key
    _set_manual_address(target, payload)

    db.expire(source, ["addresses"])
    db.expire(target, ["addresses"])
    _compact_sequences(db, source)
    _compact_sequences(db, target)
    _sync_counts(source)
    _sync_counts(target)
    record_audit(
        db,
        actor_user_id=actor_user_id,
        action="territory.address.move",
        entity_type="territory_address",
        entity_id=address.id,
        payload={
            "from_territory_id": source.id,
            "from_number": source.number,
            "to_territory_id": target.id,
            "to_number": target.number,
            "before": before,
            "after": _row_payload(address),
        },
    )
    after_history = capture_territories(db, [source.id, target.id], include_addresses=True)
    record_reversible_operation(
        db, root_territory_id=target.id,
        label=f"Spostamento indirizzo da territorio {source.number} a {target.number}",
        before=before_history, after=after_history, actor_user_id=actor_user_id,
    )
    db.commit()
    return address


def _catalog_source_number(territory: Territory) -> int:
    overrides = dict(territory.manual_overrides or {})
    try:
        return int(overrides.get("catalog_source_number", territory.number))
    except (TypeError, ValueError):
        return int(territory.number)


def renumber_territory(
    db: Session,
    territory_id: str,
    *,
    new_number: int,
    shift_intermediate: bool,
    actor_user_id: str | None,
) -> list[dict[str, int | str]]:
    if new_number < 1:
        raise ValueError("Il nuovo numero territorio deve essere positivo.")
    # Fetch the selected territory first; then scope explicitly to its book.
    selected = db.get(Territory, territory_id)
    if not selected:
        raise ValueError("Territorio non trovato.")
    territories = db.scalars(
        select(Territory).where(Territory.book == selected.book).order_by(Territory.number)
    ).all()
    old_number = int(selected.number)
    if new_number == old_number:
        return []

    occupied = next((row for row in territories if row.number == new_number and row.id != selected.id), None)
    if occupied is not None and not shift_intermediate:
        raise ValueError("Il numero di destinazione è già occupato. Attiva la scalatura automatica.")

    if shift_intermediate:
        if old_number < new_number:
            affected = [row for row in territories if old_number < row.number <= new_number]
            final_numbers = {row.id: int(row.number) - 1 for row in affected}
        else:
            affected = [row for row in territories if new_number <= row.number < old_number]
            final_numbers = {row.id: int(row.number) + 1 for row in affected}
    else:
        affected = []
        final_numbers = {}
    final_numbers[selected.id] = new_number

    # Ensure the resulting set is collision-free before changing anything.
    unaffected_numbers = {int(row.number) for row in territories if row.id not in final_numbers}
    planned_numbers = list(final_numbers.values())
    if len(planned_numbers) != len(set(planned_numbers)) or any(number in unaffected_numbers for number in planned_numbers):
        raise ValueError("La rinumerazione produrrebbe numeri duplicati.")

    changing = [row for row in territories if row.id in final_numbers]
    before_history = capture_territories(db, [row.id for row in changing], include_addresses=False)
    changes: list[dict[str, int | str]] = []
    for row in changing:
        before = int(row.number)
        after = int(final_numbers[row.id])
        overrides = dict(row.manual_overrides or {})
        if not overrides.get("created_manual") and "catalog_source_number" not in overrides:
            overrides["catalog_source_number"] = before
        overrides["number"] = True
        row.manual_overrides = overrides
        changes.append({"territory_id": row.id, "from": before, "to": after})

    # Two-phase temporary numbering avoids the unique(book, number) constraint while shifting.
    floor = max([abs(int(row.number)) for row in territories] + [new_number, 1]) + 1000
    for index, row in enumerate(changing, start=1):
        row.number = -(floor + index)
    db.flush()
    for row in changing:
        row.number = int(final_numbers[row.id])
    db.flush()

    record_audit(
        db,
        actor_user_id=actor_user_id,
        action="territory.renumber",
        entity_type="territory",
        entity_id=selected.id,
        payload={
            "book": selected.book.value,
            "requested_from": old_number,
            "requested_to": new_number,
            "shift_intermediate": bool(shift_intermediate),
            "changes": sorted(changes, key=lambda item: int(item["from"])),
        },
    )
    after_history = capture_territories(db, [row.id for row in changing], include_addresses=False)
    record_reversible_operation(
        db, root_territory_id=selected.id,
        label=f"Rinumerazione territorio {old_number} → {new_number}",
        before=before_history, after=after_history, actor_user_id=actor_user_id,
    )
    db.commit()
    return changes
