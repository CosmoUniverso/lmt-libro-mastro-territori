from sqlalchemy import and_, or_, select, update

from app.models import Assignment, AssignmentStatus, Territory


def lock_territories(db, ids):
    """Serialize every mutation of the movement timeline, across all supports."""
    statement = select(Territory.id).where(Territory.id.in_(ids)).order_by(Territory.id)
    if db.get_bind().dialect.name == "sqlite":
        db.execute(update(Territory).where(Territory.id.in_(ids)).values(id=Territory.id))
    else:
        db.execute(statement.with_for_update()).all()


def overlapping_movement(db, territory_id, start, end=None, *, exclude=None):
    statement = select(Assignment.id).where(
        Assignment.territory_id == territory_id,
        Assignment.status != AssignmentStatus.canceled,
        or_(Assignment.completed_at.is_(None), Assignment.completed_at > start),
    )
    if end is not None:
        statement = statement.where(Assignment.checked_out_at < end)
    if exclude is not None:
        statement = statement.where(Assignment.id != exclude)
    return db.scalar(statement.limit(1))


def legacy_conflicts(connection):
    """Return references only. The migration never edits movements."""
    assignments = Assignment.__table__
    old, new = assignments.alias("a"), assignments.alias("b")
    territory = Territory.__table__
    return connection.execute(
        select(territory.c.book, territory.c.number, old.c.id, new.c.id)
        .join(old, old.c.territory_id == territory.c.id)
        .join(new, and_(new.c.territory_id == old.c.territory_id, old.c.id < new.c.id))
        .where(
            old.c.status != AssignmentStatus.canceled, new.c.status != AssignmentStatus.canceled,
            or_(
                and_(old.c.status == AssignmentStatus.open, new.c.status == AssignmentStatus.open),
                and_(or_(old.c.completed_at.is_(None), old.c.completed_at > new.c.checked_out_at),
                     or_(new.c.completed_at.is_(None), new.c.completed_at > old.c.checked_out_at)),
            ),
        ).order_by(territory.c.book, territory.c.number, old.c.id, new.c.id)
    ).all()
