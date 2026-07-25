from datetime import datetime, timedelta, timezone

from app.services.assignments import checkout, return_assignment
from app.services.availability import availability_report
from app.services.catalog import create_person, create_territory


def test_availability_orders_oldest_return_first(db, admin):
    person = create_person(db, "Disponibilità Test", None, admin.id)
    old = create_territory(db, 10, None, admin.id)
    recent = create_territory(db, 11, None, admin.id)
    never = create_territory(db, 12, None, admin.id)
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)

    first = checkout(db, territory_id=old.id, person_id=person.id, copy_kinds=["physical"], checked_out_at=base, actor_user_id=admin.id)
    return_assignment(db, assignment_id=first.id, returned_at=base + timedelta(days=2), actor_user_id=admin.id)
    second = checkout(db, territory_id=recent.id, person_id=person.id, copy_kinds=["physical"], checked_out_at=base, actor_user_id=admin.id)
    return_assignment(db, assignment_id=second.id, returned_at=base + timedelta(days=20), actor_user_id=admin.id)

    report = availability_report(db, as_of=base + timedelta(days=30))
    assert [row["territory_number"] for row in report["returned_oldest_first"]] == [10, 11]
    assert [row["territory_number"] for row in report["never_returned"]] == [12]
    assert all(row["zone_name"] == "Zona da definire" for row in report["returned_oldest_first"] + report["never_returned"])
