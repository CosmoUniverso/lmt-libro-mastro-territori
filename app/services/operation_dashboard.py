from collections import defaultdict
from datetime import datetime, timezone

from dateutil.relativedelta import relativedelta
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models import Assignment, AssignmentCopy, AssignmentStatus, Territory, TerritoryAddress, TerritoryBook, TerritoryZone
from app.services.tenant_configuration import effective_overdue_months
from app.timeutils import ensure_utc


def territory_operations(db: Session, book: TerritoryBook, *, include_addresses: bool) -> dict:
    catalog = db.execute(
        select(Territory, Territory.assignments.any(Assignment.status == AssignmentStatus.open)).options(
            selectinload(Territory.copies), selectinload(Territory.zone),
        ).where(Territory.book == book).order_by(Territory.number, Territory.id)
    ).all()
    territories = [territory for territory, has_open in catalog if territory.is_active or has_open]
    ids = [row.id for row in territories]
    open_assignments = db.scalars(
        select(Assignment).options(
            selectinload(Assignment.person),
            selectinload(Assignment.campaign),
            selectinload(Assignment.tags),
            selectinload(Assignment.copies).selectinload(AssignmentCopy.copy),
        ).where(Assignment.territory_id.in_(ids), Assignment.status == AssignmentStatus.open)
        .order_by(Assignment.checked_out_at.desc(), Assignment.created_at.desc(), Assignment.id)
    ).all()
    grouped = defaultdict(list)
    overdue_months = effective_overdue_months(db)
    now = datetime.now(timezone.utc)
    cutoff = now - relativedelta(months=overdue_months)
    for assignment in open_assignments:
        copies = [link for link in assignment.recorded_copies if link.returned_at is None]
        checked_out = ensure_utc(assignment.checked_out_at)
        grouped[assignment.territory_id].append({
            "assignment": assignment, "copies": copies, "overdue": checked_out <= cutoff,
            "days_out": max(0, (now - checked_out).days),
        })

    events = {
        territory_id: last_out
        for territory_id, last_out in db.execute(
            select(Assignment.territory_id, func.max(Assignment.checked_out_at))
            .where(Assignment.territory_id.in_(ids), Assignment.status != AssignmentStatus.canceled)
            .group_by(Assignment.territory_id)
        )
    }
    returns = dict(db.execute(
        select(Assignment.territory_id, func.max(Assignment.completed_at))
        .where(Assignment.territory_id.in_(ids), Assignment.status == AssignmentStatus.completed)
        .group_by(Assignment.territory_id)
    ).all())
    addresses = defaultdict(list)
    if include_addresses:
        for territory_id, address, street, civic, families in db.execute(
            select(TerritoryAddress.territory_id, TerritoryAddress.full_address, TerritoryAddress.street,
                   TerritoryAddress.civic, TerritoryAddress.families)
            .where(TerritoryAddress.territory_id.in_(ids))
        ):
            addresses[territory_id].append((address, " ".join(filter(None, (street, civic))), families))
    cards = []
    for territory in territories:
        rows = grouped.get(territory.id, [])
        state = "out" if rows else "free" if territory.is_active else "archived"
        assignable = state == "free" and any(copy.kind.value == "physical" and copy.is_active
                                             for copy in territory.copies)
        last_out, last_return = events.get(territory.id), returns.get(territory.id)
        entries = addresses.get(territory.id, [])
        cards.append({
            "territory": territory,
            "state": state,
            "assignable": assignable,
            "rows": rows,
            "last_out": last_out,
            "last_return": last_return,
            "last_out_order": ensure_utc(last_out).timestamp() if last_out else "",
            "last_open_order": ensure_utc(rows[0]["assignment"].checked_out_at).timestamp() if rows else "",
            "last_return_order": ensure_utc(last_return).timestamp() if last_return else "",
            "overdue": any(row["overdue"] for row in rows),
            "address_index": [list(dict.fromkeys(filter(None, entry[:2]))) for entry in entries],
            "address_count": len(entries),
            "family_total": sum(entry[2] for entry in entries) if entries else territory.family_count,
        })
    zones = db.scalars(select(TerritoryZone).where(
        or_(TerritoryZone.is_active.is_(True), TerritoryZone.id.in_({row.zone_id for row in territories})),
    ).order_by(TerritoryZone.normalized_name, TerritoryZone.id)).all()
    total = len(catalog)
    available = sum(item["state"] == "free" for item in cards)
    return {
        "territory_cards": cards, "zones": zones,
        "selectable_cards": [item for item in cards if item["assignable"]],
        "out_territory_count": len(grouped),
        "available_count": available,
        "catalog_total": total,
        "excluded_count": total - available - len(grouped),
        "overdue_count": sum(item["overdue"] for item in cards),
        "overdue_months": overdue_months,
    }
