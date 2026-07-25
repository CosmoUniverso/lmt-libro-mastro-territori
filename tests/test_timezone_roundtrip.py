from datetime import datetime, timedelta, timezone

from app.db import SessionLocal
from app.services.assignments import checkout, return_assignment
from app.services.catalog import create_person, create_territory


def test_return_after_new_session_handles_sqlite_timezone(db, admin):
    territory = create_territory(db, 60, None, admin.id)
    person = create_person(db, "Timezone Test", None, admin.id)
    out = datetime(2026, 1, 1, tzinfo=timezone.utc)
    assignment = checkout(db, territory_id=territory.id, person_id=person.id, copy_kinds=["physical"], checked_out_at=out, actor_user_id=admin.id)
    assignment_id = assignment.id
    db.close()
    with SessionLocal() as second:
        returned = return_assignment(second, assignment_id=assignment_id, returned_at=out + timedelta(days=1), actor_user_id=admin.id)
        assert returned.completed_at is not None
