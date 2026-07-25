from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.models import (
    Assignment,
    AssignmentCopy,
    AssignmentStatus,
    Campaign,
    CopyKind,
    Notification,
    Person,
    Tag,
    Territory,
    TerritoryCopy,
)
from app.services.audit import record_audit


class AssignmentConflict(ValueError):
    pass


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _kinds(values: list[str | CopyKind]) -> list[CopyKind]:
    result = []
    for value in values:
        kind = value if isinstance(value, CopyKind) else CopyKind(value)
        if kind not in result:
            result.append(kind)
    if not result:
        raise ValueError("Selezionare almeno una copia")
    return result


def checkout(
    db: Session,
    *,
    territory_id: str,
    person_id: str,
    copy_kinds: list[str | CopyKind],
    checked_out_at: datetime,
    actor_user_id: str | None,
    notes: str | None = None,
    campaign_id: str | None = None,
    tag_ids: list[str] | None = None,
) -> Assignment:
    checked_out_at = _aware(checked_out_at)
    kinds = _kinds(copy_kinds)
    territory = db.scalar(
        select(Territory)
        .options(selectinload(Territory.copies))
        .where(Territory.id == territory_id, Territory.is_active.is_(True))
    )
    person = db.get(Person, person_id)
    if not territory:
        raise ValueError("Territorio non trovato o disattivato")
    if not person or not person.is_active:
        raise ValueError("Persona non trovata o disattivata")

    campaign = None
    if campaign_id:
        campaign = db.get(Campaign, campaign_id)
        if not campaign or not campaign.is_active:
            raise ValueError("Campagna non trovata o archiviata")
    tags = []
    if tag_ids:
        unique_tag_ids = list(dict.fromkeys(tag_ids))
        tags = db.scalars(select(Tag).where(Tag.id.in_(unique_tag_ids))).all()
        if len(tags) != len(unique_tag_ids):
            raise ValueError("Uno o più tag non esistono")

    selected = [copy for copy in territory.copies if copy.kind in kinds and copy.is_active]
    if len(selected) != len(kinds):
        raise ValueError("Una delle copie richieste non esiste o è disattivata")

    active_copy_ids = set(
        db.scalars(
            select(AssignmentCopy.copy_id).where(
                AssignmentCopy.copy_id.in_([copy.id for copy in selected]),
                AssignmentCopy.returned_at.is_(None),
            )
        ).all()
    )
    if active_copy_ids:
        busy = [copy.kind.value for copy in selected if copy.id in active_copy_ids]
        raise AssignmentConflict("Copie già assegnate: " + ", ".join(busy))

    assignment = Assignment(
        territory_id=territory.id,
        person_id=person.id,
        campaign_id=campaign.id if campaign else None,
        checked_out_at=checked_out_at,
        status=AssignmentStatus.open,
        notes=notes,
        created_by_user_id=actor_user_id,
    )
    assignment.tags = tags
    db.add(assignment)
    db.flush()
    for copy in selected:
        db.add(
            AssignmentCopy(
                assignment_id=assignment.id,
                copy_id=copy.id,
                checked_out_at=checked_out_at,
            )
        )
    record_audit(
        db,
        actor_user_id=actor_user_id,
        action="assignment.checked_out",
        entity_type="assignment",
        entity_id=assignment.id,
        payload={
            "territory_number": territory.number,
            "person": person.display_name,
            "copy_kinds": [kind.value for kind in kinds],
            "checked_out_at": checked_out_at.isoformat(),
            "campaign_id": campaign.id if campaign else None,
            "tag_ids": [tag.id for tag in tags],
        },
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AssignmentConflict("Una copia è stata assegnata contemporaneamente da un altro utente") from exc
    return get_assignment(db, assignment.id)


def get_assignment(db: Session, assignment_id: str) -> Assignment:
    assignment = db.scalar(
        select(Assignment)
        .options(
            selectinload(Assignment.copies).selectinload(AssignmentCopy.copy),
            selectinload(Assignment.territory),
            selectinload(Assignment.person),
        )
        .where(Assignment.id == assignment_id)
    )
    if not assignment:
        raise ValueError("Assegnazione non trovata")
    return assignment


def return_assignment(
    db: Session,
    *,
    assignment_id: str,
    returned_at: datetime,
    actor_user_id: str | None,
    copy_kinds: list[str | CopyKind] | None = None,
) -> Assignment:
    returned_at = _aware(returned_at)
    assignment = get_assignment(db, assignment_id)
    if assignment.completed_at is not None:
        raise ValueError("Assegnazione già chiusa")
    if returned_at < _aware(assignment.checked_out_at):
        raise ValueError("Il rientro non può precedere l'uscita")

    kinds = _kinds(copy_kinds) if copy_kinds else None
    open_links = [link for link in assignment.copies if link.returned_at is None]
    selected = [link for link in open_links if kinds is None or link.copy.kind in kinds]
    if not selected:
        raise ValueError("Nessuna copia aperta corrisponde alla richiesta")

    for link in selected:
        link.returned_at = returned_at

    remaining = [link for link in assignment.copies if link.returned_at is None and link not in selected]
    if not remaining:
        assignment.completed_at = returned_at
        assignment.status = AssignmentStatus.completed
        assignment.closed_by_user_id = actor_user_id
        for notification in db.scalars(
            select(Notification).where(
                Notification.assignment_id == assignment.id,
                Notification.resolved_at.is_(None),
            )
        ):
            notification.resolved_at = returned_at

    record_audit(
        db,
        actor_user_id=actor_user_id,
        action="assignment.returned",
        entity_type="assignment",
        entity_id=assignment.id,
        payload={
            "returned_at": returned_at.isoformat(),
            "copy_kinds": [link.copy.kind.value for link in selected],
            "completed": not remaining,
        },
    )
    db.commit()
    return get_assignment(db, assignment.id)
