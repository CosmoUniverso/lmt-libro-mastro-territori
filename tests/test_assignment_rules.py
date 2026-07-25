from datetime import datetime, timedelta, timezone

import pytest

from app.services.assignments import AssignmentConflict, checkout, return_assignment
from app.services.catalog import create_person, create_territory


def test_both_copies_count_as_single_assignment(db, admin):
    territory = create_territory(db, 1, None, admin.id)
    person = create_person(db, "Mario Rossi", None, admin.id)
    out = datetime(2026, 1, 1, tzinfo=timezone.utc)
    assignment = checkout(
        db,
        territory_id=territory.id,
        person_id=person.id,
        copy_kinds=["physical", "digital"],
        checked_out_at=out,
        actor_user_id=admin.id,
    )
    assert len(assignment.copies) == 2
    returned = return_assignment(
        db,
        assignment_id=assignment.id,
        returned_at=out + timedelta(days=10),
        actor_user_id=admin.id,
    )
    assert returned.completed_at is not None


def test_same_copy_cannot_be_checked_out_twice(db, admin):
    territory = create_territory(db, 2, None, admin.id)
    person = create_person(db, "Luigi Bianchi", None, admin.id)
    out = datetime(2026, 1, 1, tzinfo=timezone.utc)
    checkout(
        db,
        territory_id=territory.id,
        person_id=person.id,
        copy_kinds=["physical"],
        checked_out_at=out,
        actor_user_id=admin.id,
    )
    with pytest.raises(AssignmentConflict):
        checkout(
            db,
            territory_id=territory.id,
            person_id=person.id,
            copy_kinds=["physical"],
            checked_out_at=out,
            actor_user_id=admin.id,
        )


def test_physical_and_digital_can_be_out_separately(db, admin):
    territory = create_territory(db, 3, None, admin.id)
    p1 = create_person(db, "Persona Uno", None, admin.id)
    p2 = create_person(db, "Persona Due", None, admin.id)
    out = datetime(2026, 1, 1, tzinfo=timezone.utc)
    a1 = checkout(db, territory_id=territory.id, person_id=p1.id, copy_kinds=["physical"], checked_out_at=out, actor_user_id=admin.id)
    a2 = checkout(db, territory_id=territory.id, person_id=p2.id, copy_kinds=["digital"], checked_out_at=out, actor_user_id=admin.id)
    assert a1.id != a2.id
