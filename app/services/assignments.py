from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.models import (
    Assignment,
    AssignmentCopy,
    AssignmentStatus,
    Campaign,
    CopyKind,
    Notification,
    Tag,
    Territory,
    TerritoryBook,
    TerritoryCopy,
)
from app.services.audit import record_audit
from app.services.catalog import lock_person
from app.services.movement_integrity import lock_territories, overlapping_movement


class AssignmentConflict(ValueError):
    pass


def lock_copies(db: Session, copy_ids: list[str], *, shared: bool = False) -> None:
    if db.get_bind().dialect.name == "sqlite":
        db.execute(update(TerritoryCopy).where(TerritoryCopy.id.in_(copy_ids)).values(id=TerritoryCopy.id))
    else:
        db.scalars(select(TerritoryCopy.id).where(TerritoryCopy.id.in_(copy_ids))
                   .order_by(TerritoryCopy.id).with_for_update(read=shared)).all()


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
    book: TerritoryBook | None = None,
    reject_history_overlap: bool = False,
    commit: bool = True,
) -> Assignment:
    checked_out_at = _aware(checked_out_at)
    kinds = _kinds(copy_kinds)
    if kinds != [CopyKind.physical]:
        raise ValueError("Le nuove assegnazioni sono esclusivamente cartacee")
    person = lock_person(db, person_id)
    lock_territories(db, [territory_id])
    territory = db.scalar(
        select(Territory)
        .options(selectinload(Territory.copies))
        .where(Territory.id == territory_id, Territory.is_active.is_(True))
    )
    if not territory:
        raise ValueError("Territorio non trovato o disattivato")
    if book is not None and territory.book != book:
        raise ValueError("Il territorio non appartiene al registro selezionato")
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
        tags = db.scalars(select(Tag).where(Tag.id.in_(unique_tag_ids), Tag.is_active.is_(True))).all()
        if len(tags) != len(unique_tag_ids):
            raise ValueError("Uno o più tag non esistono o sono archiviati")

    selected = [copy for copy in territory.copies if copy.kind in kinds and copy.is_active]
    if len(selected) != len(kinds):
        raise ValueError("Una delle copie richieste non esiste o è disattivata")
    lock_copies(db, [copy.id for copy in selected], shared=True)
    if not db.scalar(select(Territory.is_active).where(Territory.id == territory.id)):
        raise ValueError("Il territorio è stato archiviato. Aggiorna lo sportello")
    if not lock_person(db, person_id).is_active:
        raise ValueError("Il fratello è stato archiviato. Aggiorna lo sportello")

    if overlapping_movement(db, territory_id, checked_out_at):
        raise AssignmentConflict("Territorio già assegnato o data sovrapposta allo storico")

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
    try:
        db.flush()
    except IntegrityError as exc:
        if commit:
            db.rollback()
        raise AssignmentConflict("Territorio già assegnato") from exc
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
        if commit:
            db.commit()
        else:
            db.flush()
    except IntegrityError as exc:
        if commit:
            db.rollback()
        raise AssignmentConflict("Territorio già assegnato") from exc
    return get_assignment(db, assignment.id)


def get_assignment(db: Session, assignment_id: str, *, lock: bool = False) -> Assignment:
    query = (
        select(Assignment)
        .options(
            selectinload(Assignment.copies).selectinload(AssignmentCopy.copy),
            selectinload(Assignment.territory),
            selectinload(Assignment.person),
        )
        .where(Assignment.id == assignment_id)
    )
    if lock:
        if db.get_bind().dialect.name == "sqlite":
            db.execute(update(Assignment).where(Assignment.id == assignment_id).values(id=Assignment.id))
        else:
            query = query.with_for_update()
        query = query.execution_options(populate_existing=True)
    assignment = db.scalar(query)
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
    commit: bool = True,
) -> Assignment:
    returned_at = _aware(returned_at)
    assignment = get_assignment(db, assignment_id, lock=True)
    lock_territories(db, [assignment.territory_id])
    if assignment.status == AssignmentStatus.canceled:
        raise ValueError("Assegnazione annullata")
    if assignment.completed_at is not None:
        raise ValueError("Assegnazione già chiusa")
    if returned_at < _aware(assignment.checked_out_at):
        raise ValueError("Il rientro non può precedere l'uscita")

    kinds = set(_kinds(copy_kinds)) if copy_kinds else None
    open_links = [link for link in assignment.recorded_copies if link.returned_at is None]
    if kinds is not None and kinds != {link.copy.kind for link in open_links}:
        raise ValueError("Il rientro deve chiudere l'intera assegnazione")
    latest = max((_aware(link.returned_at) for link in assignment.recorded_copies if link.returned_at),
                 default=_aware(assignment.checked_out_at))
    if returned_at < latest:
        raise ValueError("La data precede un rientro già registrato")
    selected = open_links
    if not selected:
        raise ValueError("Nessuna copia aperta corrisponde alla richiesta")

    lock_copies(db, [link.copy_id for link in selected])
    for link in selected:
        link.returned_at = returned_at

    remaining = [link for link in open_links if link not in selected]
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
    if commit:
        db.commit()
    else:
        db.flush()
    return get_assignment(db, assignment.id)
