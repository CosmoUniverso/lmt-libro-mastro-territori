from datetime import datetime, timezone

from dateutil.relativedelta import relativedelta
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models import Assignment, Territory


def _aware(value: datetime | None) -> datetime:
    if value is None:
        return datetime.now(timezone.utc)
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def circulation_report(db: Session, as_of: datetime | None = None) -> dict:
    """Conta ogni assegnazione completata una sola volta.

    Un'assegnazione con copia fisica e digitale vale comunque 1.
    """
    end = _aware(as_of)
    start_6m = end - relativedelta(months=6)
    start_12m = end - relativedelta(months=12)

    territories = db.scalars(
        select(Territory)
        .options(selectinload(Territory.zone))
        .where(Territory.is_active.is_(True))
        .order_by(Territory.number)
    ).all()

    counts_6 = dict(
        db.execute(
            select(Assignment.territory_id, func.count(Assignment.id))
            .where(Assignment.completed_at >= start_6m, Assignment.completed_at <= end)
            .group_by(Assignment.territory_id)
        ).all()
    )
    counts_12 = dict(
        db.execute(
            select(Assignment.territory_id, func.count(Assignment.id))
            .where(Assignment.completed_at >= start_12m, Assignment.completed_at <= end)
            .group_by(Assignment.territory_id)
        ).all()
    )
    last_returns = dict(
        db.execute(
            select(Assignment.territory_id, func.max(Assignment.completed_at))
            .where(Assignment.completed_at.is_not(None))
            .group_by(Assignment.territory_id)
        ).all()
    )

    rows = []
    for territory in territories:
        rows.append(
            {
                "territory_id": territory.id,
                "territory_number": territory.number,
                "zone_name": territory.zone.name,
                "returns_6m": int(counts_6.get(territory.id, 0)),
                "returns_12m": int(counts_12.get(territory.id, 0)),
                "last_return_at": last_returns.get(territory.id),
            }
        )

    return {
        "as_of": end,
        "period_6m": {"from": start_6m, "to": end},
        "period_12m": {"from": start_12m, "to": end},
        "totals": {
            "returns_6m": sum(row["returns_6m"] for row in rows),
            "returns_12m": sum(row["returns_12m"] for row in rows),
            "territories_with_returns_6m": sum(row["returns_6m"] > 0 for row in rows),
            "territories_with_returns_12m": sum(row["returns_12m"] > 0 for row in rows),
            "territories_total": len(rows),
        },
        "territories": rows,
        "counting_rule": "one_completed_assignment_equals_one_return_regardless_of_copy_count",
    }
