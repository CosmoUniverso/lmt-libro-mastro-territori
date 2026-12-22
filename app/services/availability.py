from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models import Assignment, AssignmentStatus, Territory, TerritoryBook


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _book(value: str | TerritoryBook) -> TerritoryBook:
    return value if isinstance(value, TerritoryBook) else TerritoryBook(value)


def availability_report(
    db: Session,
    as_of: datetime | None = None,
    *,
    book: str | TerritoryBook = TerritoryBook.ordinary,
) -> dict:
    selected_book = _book(book)
    now = _aware(as_of) or datetime.now(timezone.utc)
    territories = db.scalars(
        select(Territory)
        .options(selectinload(Territory.copies), selectinload(Territory.zone))
        .where(Territory.is_active.is_(True), Territory.book == selected_book)
        .order_by(Territory.number)
    ).all()
    territory_ids = select(Territory.id).where(Territory.book == selected_book)
    out_ids = set(db.scalars(select(Assignment.territory_id).where(
        Assignment.status == AssignmentStatus.open, Assignment.territory_id.in_(territory_ids),
    )))
    last_returns = dict(
        db.execute(
            select(Assignment.territory_id, func.max(Assignment.completed_at))
            .where(
                Assignment.completed_at.is_not(None),
                Assignment.status == AssignmentStatus.completed,
                Assignment.territory_id.in_(territory_ids),
            )
            .group_by(Assignment.territory_id)
        ).all()
    )

    returned: list[dict] = []
    never_returned: list[dict] = []
    for territory in territories:
        last_return = _aware(last_returns.get(territory.id))
        row = {
            "territory_id": territory.id,
            "territory_number": territory.number,
            "book": territory.book.value,
            "zone_name": territory.zone.name,
            "available": territory.id not in out_ids,
            "fully_available": territory.id not in out_ids,
            "last_return_at": last_return,
            "days_since_return": (now - last_return).days if last_return else None,
        }
        (returned if last_return else never_returned).append(row)

    returned.sort(key=lambda row: (row["last_return_at"], row["territory_number"]))
    never_returned.sort(key=lambda row: row["territory_number"])
    return {
        "as_of": now,
        "book": selected_book.value,
        "returned_oldest_first": returned,
        "never_returned": never_returned,
        "totals": {
            "territories": len(territories),
            "fully_available": sum(row["fully_available"] for row in returned + never_returned),
            "never_returned": len(never_returned),
        },
    }
