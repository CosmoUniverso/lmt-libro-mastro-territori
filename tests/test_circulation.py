from datetime import datetime, timezone

from app.services.assignments import checkout, return_assignment
from app.services.catalog import create_person, create_territory
from app.services.circulation import circulation_report


def complete(db, admin, territory, person, out, returned, copies):
    assignment = checkout(
        db,
        territory_id=territory.id,
        person_id=person.id,
        copy_kinds=copies,
        checked_out_at=out,
        actor_user_id=admin.id,
    )
    return_assignment(db, assignment_id=assignment.id, returned_at=returned, actor_user_id=admin.id)


def test_both_copies_are_one_return_in_circulation(db, admin):
    territory = create_territory(db, 10, None, admin.id)
    person = create_person(db, "Mario Rossi", None, admin.id)
    complete(
        db,
        admin,
        territory,
        person,
        datetime(2026, 6, 1, tzinfo=timezone.utc),
        datetime(2026, 6, 10, tzinfo=timezone.utc),
        ["physical", "digital"],
    )
    report = circulation_report(db, as_of=datetime(2026, 7, 25, tzinfo=timezone.utc))
    row = report["territories"][0]
    assert row["returns_6m"] == 1
    assert row["returns_12m"] == 1
    assert row["zone_name"] == "Zona da definire"
    assert report["totals"]["returns_6m"] == 1


def test_six_and_twelve_month_windows(db, admin):
    territory = create_territory(db, 11, None, admin.id)
    person = create_person(db, "Anna Verdi", None, admin.id)
    complete(db, admin, territory, person, datetime(2026, 6, 1, tzinfo=timezone.utc), datetime(2026, 6, 2, tzinfo=timezone.utc), ["physical"])
    complete(db, admin, territory, person, datetime(2025, 10, 1, tzinfo=timezone.utc), datetime(2025, 10, 2, tzinfo=timezone.utc), ["digital"])
    complete(db, admin, territory, person, datetime(2024, 1, 1, tzinfo=timezone.utc), datetime(2024, 1, 2, tzinfo=timezone.utc), ["physical"])
    report = circulation_report(db, as_of=datetime(2026, 7, 25, tzinfo=timezone.utc))
    row = report["territories"][0]
    assert row["returns_6m"] == 1
    assert row["returns_12m"] == 2
