from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models import Assignment, AssignmentCopy, AssignmentStatus, Territory


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def availability_report(db: Session, as_of: datetime | None = None) -> dict:
    now = _aware(as_of) or datetime.now(timezone.utc)
    territories = db.scalars(
        select(Territory)
        .options(selectinload(Territory.copies), selectinload(Territory.zone))
        .where(Territory.is_active.is_(True))
        .order_by(Territory.number)
    ).all()
    active_copy_ids = set(
        db.scalars(
            select(AssignmentCopy.copy_id)
            .join(Assignment)
            .where(Assignment.status == AssignmentStatus.open, AssignmentCopy.returned_at.is_(None))
        ).all()
    )
    last_returns = dict(
        db.execute(
            select(Assignment.territory_id, func.max(Assignment.completed_at))
            .where(Assignment.completed_at.is_not(None))
            .group_by(Assignment.territory_id)
        ).all()
    )

    returned: list[dict] = []
    never_returned: list[dict] = []
    for territory in territories:
        states = {copy.kind.value: copy.id not in active_copy_ids for copy in territory.copies}
        last_return = _aware(last_returns.get(territory.id))
        row = {
            "territory_id": territory.id,
            "territory_number": territory.number,
            "zone_name": territory.zone.name,
            "physical_available": states.get("physical", False),
            "digital_available": states.get("digital", False),
            "fully_available": all(states.get(kind, False) for kind in ("physical", "digital")),
            "last_return_at": last_return,
            "days_since_return": (now - last_return).days if last_return else None,
        }
        (returned if last_return else never_returned).append(row)

    returned.sort(key=lambda row: (row["last_return_at"], row["territory_number"]))
    never_returned.sort(key=lambda row: row["territory_number"])
    return {
        "as_of": now,
        "returned_oldest_first": returned,
        "never_returned": never_returned,
        "totals": {
            "territories": len(territories),
            "fully_available": sum(row["fully_available"] for row in returned + never_returned),
            "never_returned": len(never_returned),
        },
    }
