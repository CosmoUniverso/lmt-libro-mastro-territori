from datetime import datetime, timezone

from sqlalchemy import select

from app.models import Notification, Role, User
from app.security import hash_password
from app.services.assignments import checkout
from app.services.catalog import create_person, create_territory
from app.services.notifications import check_overdue


def test_overdue_notifications_are_deduplicated(db, admin):
    role = db.scalar(select(Role).where(Role.name == "territory_department"))
    recipient = User(username="reparto", password_hash=hash_password("password"), roles=[role])
    db.add(recipient)
    db.commit()
    territory = create_territory(db, 70, None, admin.id)
    person = create_person(db, "Ritardo Test", None, admin.id)
    checkout(db, territory_id=territory.id, person_id=person.id, copy_kinds=["physical"], checked_out_at=datetime(2026, 1, 1, tzinfo=timezone.utc), actor_user_id=admin.id)
    now = datetime(2026, 7, 25, tzinfo=timezone.utc)
    assert check_overdue(db, now=now) == 1
    assert check_overdue(db, now=now) == 0
    assert len(db.scalars(select(Notification)).all()) == 1
