from datetime import datetime, timezone

from dateutil.relativedelta import relativedelta
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import get_settings
from app.models import Assignment, AssignmentStatus, Notification, Role, User


def check_overdue(db: Session, now: datetime | None = None) -> int:
    settings = get_settings()
    now = now or datetime.now(timezone.utc)
    threshold = now - relativedelta(months=settings.overdue_months)

    assignments = db.scalars(
        select(Assignment)
        .options(selectinload(Assignment.territory), selectinload(Assignment.person))
        .where(
            Assignment.status == AssignmentStatus.open,
            Assignment.checked_out_at <= threshold,
        )
    ).all()
    recipients = db.scalars(
        select(User)
        .join(User.roles)
        .where(Role.name == "territory_department", User.is_active.is_(True))
        .distinct()
    ).all()

    created = 0
    for assignment in assignments:
        for user in recipients:
            key = f"overdue:{assignment.id}:{user.id}"
            if db.scalar(select(Notification.id).where(Notification.dedupe_key == key)):
                continue
            db.add(
                Notification(
                    user_id=user.id,
                    assignment_id=assignment.id,
                    kind="assignment_overdue",
                    message=(
                        f"Territorio {assignment.territory.number} fuori dal "
                        f"{assignment.checked_out_at.date().isoformat()} a {assignment.person.display_name}."
                    ),
                    dedupe_key=key,
                )
            )
            created += 1
    db.commit()
    return created
