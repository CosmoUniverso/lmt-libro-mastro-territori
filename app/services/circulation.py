from datetime import datetime, timezone

from dateutil.relativedelta import relativedelta
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models import Assignment, AssignmentStatus, Territory, TerritoryBook


def _aware(value: datetime | None) -> datetime:
    if value is None:
        return datetime.now(timezone.utc)
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _count_by_territory(db: Session, *conditions) -> dict[str, int]:
    return {
        territory_id: int(count)
        for territory_id, count in db.execute(
            select(Assignment.territory_id, func.count(Assignment.id))
            .where(*conditions)
            .group_by(Assignment.territory_id)
        ).all()
    }


def _last_by_territory(db: Session, column, *conditions) -> dict[str, datetime]:
    return dict(
        db.execute(
            select(Assignment.territory_id, func.max(column))
            .where(*conditions)
            .group_by(Assignment.territory_id)
        ).all()
    )


def circulation_report(
    db: Session,
    as_of: datetime | None = None,
    *,
    zone_id: str | None = None,
    include_inactive: bool = False,
    book: str | TerritoryBook = TerritoryBook.ordinary,
) -> dict:
    """Produce il report completo di uscite e rientri dei territori.

    Ogni riga di ``Assignment`` rappresenta una singola predicazione del territorio:
    una consegna che include sia copia fisica sia copia digitale conta comunque una volta.
    """
    end = _aware(as_of)
    selected_book = book if isinstance(book, TerritoryBook) else TerritoryBook(book)
    start_6m = end - relativedelta(months=6)
    start_12m = end - relativedelta(months=12)

    territory_statement = (
        select(Territory)
        .options(selectinload(Territory.zone))
        .where(Territory.book == selected_book)
        .order_by(Territory.number)
    )
    if not include_inactive:
        territory_statement = territory_statement.where(Territory.is_active.is_(True))
    if zone_id:
        territory_statement = territory_statement.where(Territory.zone_id == zone_id)
    territories = db.scalars(territory_statement).all()

    if not territories:
        return _empty_report(end, start_6m, start_12m, zone_id, include_inactive, selected_book)

    territory_ids_statement = select(Territory.id).where(Territory.book == selected_book)
    if not include_inactive:
        territory_ids_statement = territory_ids_statement.where(Territory.is_active.is_(True))
    if zone_id:
        territory_ids_statement = territory_ids_statement.where(Territory.zone_id == zone_id)
    territory_filter = and_(Assignment.territory_id.in_(territory_ids_statement),
                            Assignment.status != AssignmentStatus.canceled)
    checkout_until_end = and_(territory_filter, Assignment.checked_out_at <= end)
    return_until_end = and_(
        territory_filter,
        Assignment.completed_at.is_not(None),
        Assignment.completed_at <= end,
    )

    checkouts_6m = _count_by_territory(
        db,
        checkout_until_end,
        Assignment.checked_out_at >= start_6m,
    )
    checkouts_12m = _count_by_territory(
        db,
        checkout_until_end,
        Assignment.checked_out_at >= start_12m,
    )
    checkouts_all = _count_by_territory(db, checkout_until_end)

    returns_6m = _count_by_territory(
        db,
        return_until_end,
        Assignment.completed_at >= start_6m,
    )
    returns_12m = _count_by_territory(
        db,
        return_until_end,
        Assignment.completed_at >= start_12m,
    )
    returns_all = _count_by_territory(db, return_until_end)

    open_as_of = _count_by_territory(
        db,
        territory_filter,
        Assignment.checked_out_at <= end,
        or_(Assignment.completed_at.is_(None), Assignment.completed_at > end),
    )
    last_checkouts = _last_by_territory(
        db,
        Assignment.checked_out_at,
        checkout_until_end,
    )
    last_returns = _last_by_territory(
        db,
        Assignment.completed_at,
        return_until_end,
    )

    rows = []
    for territory in territories:
        rows.append(
            {
                "territory_id": territory.id,
                "territory_number": territory.number,
                "book": territory.book.value,
                "territory_title": territory.title,
                "zone_id": territory.zone_id,
                "zone_name": territory.zone.name,
                "is_active": territory.is_active,
                "checkouts_6m": checkouts_6m.get(territory.id, 0),
                "checkouts_12m": checkouts_12m.get(territory.id, 0),
                "checkouts_all_time": checkouts_all.get(territory.id, 0),
                "returns_6m": returns_6m.get(territory.id, 0),
                "returns_12m": returns_12m.get(territory.id, 0),
                "returns_all_time": returns_all.get(territory.id, 0),
                "open_assignments": open_as_of.get(territory.id, 0),
                "last_checkout_at": last_checkouts.get(territory.id),
                "last_return_at": last_returns.get(territory.id),
            }
        )

    totals = {
        "checkouts_6m": sum(row["checkouts_6m"] for row in rows),
        "checkouts_12m": sum(row["checkouts_12m"] for row in rows),
        "checkouts_all_time": sum(row["checkouts_all_time"] for row in rows),
        "returns_6m": sum(row["returns_6m"] for row in rows),
        "returns_12m": sum(row["returns_12m"] for row in rows),
        "returns_all_time": sum(row["returns_all_time"] for row in rows),
        "open_assignments": sum(row["open_assignments"] for row in rows),
        "territories_with_checkouts_6m": sum(row["checkouts_6m"] > 0 for row in rows),
        "territories_with_checkouts_12m": sum(row["checkouts_12m"] > 0 for row in rows),
        "territories_with_returns_6m": sum(row["returns_6m"] > 0 for row in rows),
        "territories_with_returns_12m": sum(row["returns_12m"] > 0 for row in rows),
        "territories_never_checked_out": sum(row["checkouts_all_time"] == 0 for row in rows),
        "territories_total": len(rows),
    }

    return {
        "as_of": end,
        "period_6m": {"from": start_6m, "to": end},
        "period_12m": {"from": start_12m, "to": end},
        "filters": {"zone_id": zone_id, "include_inactive": include_inactive, "book": selected_book.value},
        "totals": totals,
        "territories": rows,
        # Chiave legacy mantenuta per compatibilità con client v0.6/v0.7.
        "counting_rule": "one_completed_assignment_equals_one_return_regardless_of_copy_count",
        "counting_rules": {
            "checkout": "one_assignment_equals_one_territory_checkout_regardless_of_copy_count",
            "return": "one_completed_assignment_equals_one_return_regardless_of_copy_count",
        },
    }


def _empty_report(
    end: datetime,
    start_6m: datetime,
    start_12m: datetime,
    zone_id: str | None,
    include_inactive: bool,
    book: TerritoryBook,
) -> dict:
    totals = {
        "checkouts_6m": 0,
        "checkouts_12m": 0,
        "checkouts_all_time": 0,
        "returns_6m": 0,
        "returns_12m": 0,
        "returns_all_time": 0,
        "open_assignments": 0,
        "territories_with_checkouts_6m": 0,
        "territories_with_checkouts_12m": 0,
        "territories_with_returns_6m": 0,
        "territories_with_returns_12m": 0,
        "territories_never_checked_out": 0,
        "territories_total": 0,
    }
    return {
        "as_of": end,
        "period_6m": {"from": start_6m, "to": end},
        "period_12m": {"from": start_12m, "to": end},
        "filters": {"zone_id": zone_id, "include_inactive": include_inactive, "book": book.value},
        "totals": totals,
        "territories": [],
        "counting_rule": "one_completed_assignment_equals_one_return_regardless_of_copy_count",
        "counting_rules": {
            "checkout": "one_assignment_equals_one_territory_checkout_regardless_of_copy_count",
            "return": "one_completed_assignment_equals_one_return_regardless_of_copy_count",
        },
    }
