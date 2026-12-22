import hashlib
import json
import re
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Assignment, AssignmentCopy, AssignmentStatus, Campaign, CopyKind, LegacyV2ImportedRow
from app.models import Notification, Tag, Territory, User
from app.services.assignments import AssignmentConflict, get_assignment, lock_copies
from app.services.audit import record_audit
from app.services.catalog import lock_person
from app.services.movement_integrity import lock_territories, overlapping_movement
from app.timeutils import ensure_utc, format_local, parse_operation_date


def can_correct(actor: User, assignment: Assignment, author: User | None = None) -> bool:
    if actor.has_role("admin"):
        return True
    if assignment.created_by_user_id == actor.id:
        return actor.manages_movements or (actor.has_role("operator") and assignment.status == AssignmentStatus.open)
    return bool(actor.manages_movements and author and author.has_role("operator") and not author.has_role("admin"))


def _iso(value: datetime | None) -> str | None:
    return ensure_utc(value).isoformat() if value else None


def _snapshot(assignment: Assignment) -> dict:
    return {
        "status": assignment.status.value,
        "territory_id": assignment.territory_id,
        "closed_by_user_id": assignment.closed_by_user_id,
        "person_id": assignment.person_id,
        "start": _iso(assignment.checked_out_at),
        "end": _iso(assignment.completed_at),
        "canceled_at": _iso(assignment.canceled_at),
        "notes": assignment.notes,
        "campaign_id": assignment.campaign_id,
        "tag_ids": sorted(tag.id for tag in assignment.tags),
        "copies": {link.copy_id: {"out": _iso(link.checked_out_at), "in": _iso(link.returned_at)}
                   for link in assignment.recorded_copies},
    }


def assignment_revision(assignment: Assignment) -> str:
    body = json.dumps(_snapshot(assignment), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def _for_change(db: Session, assignment_id: str, actor: User, revision: str, reason: str) -> Assignment:
    assignment = get_assignment(db, assignment_id, lock=True)
    author = db.get(User, assignment.created_by_user_id) if assignment.created_by_user_id else None
    if not can_correct(actor, assignment, author):
        raise PermissionError("Serve l’autorizzazione per correggere questo movimento")
    if db.scalar(select(LegacyV2ImportedRow.id).where(LegacyV2ImportedRow.assignment_id == assignment.id)):
        raise ValueError("Per questo movimento usa l’amministrazione del registro V2")
    if assignment_revision(assignment) != revision:
        raise AssignmentConflict("La registrazione è cambiata. Controlla i valori aggiornati prima di riprovare")
    if not 5 <= len(reason.strip()) <= 500:
        raise ValueError("Inserisci una motivazione da 5 a 500 caratteri")
    return assignment


def _check_overlap(db: Session, assignment_id: str, copy_id: str,
                   start: datetime, end: datetime | None) -> None:
    statement = select(AssignmentCopy).where(
        AssignmentCopy.copy_id == copy_id, AssignmentCopy.assignment_id != assignment_id,
        AssignmentCopy.voided_at.is_(None),
        (AssignmentCopy.returned_at.is_(None) | (AssignmentCopy.returned_at > start)),
    )
    if end is not None:
        statement = statement.where(AssignmentCopy.checked_out_at < end)
    if db.scalars(statement.limit(1)).first() is not None:
        raise AssignmentConflict("Le date si sovrappongono a un altro movimento della stessa copia")


def _check_territory(db, assignment, territory_id, start, end):
    if overlapping_movement(db, territory_id, start, end, exclude=assignment.id):
        raise AssignmentConflict("Le date si sovrappongono a un altro movimento del territorio")


def _date(value: str, existing: datetime | None, *, start: datetime | None = None) -> datetime:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("Inserisci soltanto giorno, mese e anno")
    if existing is not None and value == format_local(existing, "%Y-%m-%d"):
        result = ensure_utc(existing)
    else:
        result = parse_operation_date(value, not_before=start)
    if start is not None and result < start:
        raise ValueError("Il rientro non può precedere l’uscita")
    return result


def _commit(db: Session, assignment: Assignment, actor: User, action: str, reason: str, before: dict, commit: bool) -> None:
    record_audit(db, actor_user_id=actor.id, action=action, entity_type="assignment", entity_id=assignment.id,
                 payload={"reason": reason.strip(), "before": before, "after": _snapshot(assignment)})
    try:
        if commit:
            db.commit()
        else:
            db.flush()
    except IntegrityError as exc:
        if commit:
            db.rollback()
        raise AssignmentConflict("La copia è stata assegnata o la registrazione è cambiata") from exc


def correct_assignment(
    db: Session, assignment_id: str, *, actor: User, revision: str, reason: str, person_id: str,
    copy_kinds: list[CopyKind], checked_out_on: str, returned_on: str = "", notes: str = "",
    campaign_id: str = "", tag_ids: list[str] | None = None, territory_id: str = "", commit: bool = True,
) -> Assignment:
    assignment = _for_change(db, assignment_id, actor, revision, reason)
    if assignment.status == AssignmentStatus.canceled:
        raise ValueError("Ripristina l’assegnazione prima di correggerla")
    person = lock_person(db, person_id)
    if person is None or (not person.is_active and person.id != assignment.person_id):
        raise ValueError("Nominativo non trovato o disattivato")
    campaign = db.get(Campaign, campaign_id) if campaign_id else None
    if campaign_id and (campaign is None or (not campaign.is_active and campaign.id != assignment.campaign_id)):
        raise ValueError("Campagna non trovata o archiviata")
    ids = set(tag_ids or [])
    tags = db.scalars(select(Tag).where(Tag.id.in_(ids))).all()
    current_tag_ids = {tag.id for tag in assignment.tags}
    if len(tags) != len(ids) or any(not tag.is_active and tag.id not in current_tag_ids for tag in tags):
        raise ValueError("Uno o più tag non esistono o sono archiviati")
    if len(notes) > 4000 and notes != assignment.notes:
        raise ValueError("Le note possono contenere al massimo 4.000 caratteri")
    kinds = set(copy_kinds)
    current = {link.copy.kind: link for link in assignment.recorded_copies}
    if kinds != current.keys():
        raise ValueError("Il supporto registrato resta nello storico")
    moving = bool(territory_id and territory_id != assignment.territory_id)
    if moving and not actor.manages_movements:
        raise PermissionError("Serve l’autorizzazione per cambiare territorio")
    territory = db.get(Territory, territory_id) if moving else assignment.territory
    if territory is None or territory.book != assignment.territory.book or (moving and not territory.is_active):
        raise ValueError("Scegli un territorio attivo dello stesso libro")
    copies = {copy.kind: copy for copy in territory.copies}
    if not kinds or not kinds <= copies.keys():
        raise ValueError("Scegli una copia del territorio")
    if any(not copies[kind].is_active for kind in (kinds if moving else kinds - current.keys())):
        raise ValueError("Una delle copie selezionate è disattivata")
    if assignment.status == AssignmentStatus.open and kinds != current.keys() and any(
        link.returned_at for link in current.values()
    ):
        raise ValueError("Il supporto di un’uscita parzialmente rientrata resta nello storico")

    start = _date(checked_out_on, assignment.checked_out_at)
    was_completed = assignment.status == AssignmentStatus.completed
    if bool(returned_on) != was_completed:
        raise ValueError("Per registrare un nuovo rientro usa Registra rientro")
    end = _date(returned_on, assignment.completed_at, start=start) if was_completed else None
    ends = {}
    for kind in kinds:
        old_link = current.get(kind)
        old_end = old_link.returned_at if old_link else None
        if old_end is None or old_end == assignment.completed_at:
            local_end = end
        else:
            local_end = ensure_utc(old_end)
        if local_end is not None and (local_end < start or (end is not None and local_end > end)):
            raise ValueError("Le date non sono compatibili con i rientri parziali già registrati")
        ends[kind] = local_end
    lock_territories(db, [assignment.territory_id, territory.id])
    _check_territory(db, assignment, territory.id, start, end)
    lock_copies(db, [copies[kind].id for kind in kinds] + [link.copy_id for link in current.values()])
    if moving and not db.scalar(select(Territory.is_active).where(Territory.id == territory.id)):
        raise ValueError("Il nuovo territorio è stato archiviato. Scegline un altro")
    for kind in kinds:
        _check_overlap(db, assignment.id, copies[kind].id, start, ends[kind])

    before = _snapshot(assignment)
    now = datetime.now(timezone.utc)
    all_links = {link.copy_id: link for link in assignment.copies}
    for kind, link in current.items():
        if moving or kind not in kinds:
            link.voided_at = now
    for kind in kinds:
        link = all_links.get(copies[kind].id)
        if link is None:
            link = AssignmentCopy(copy=copies[kind], copy_id=copies[kind].id)
            assignment.copies.append(link)
        link.voided_at = None
        link.checked_out_at = start
        link.returned_at = ends[kind]
    assignment.territory = territory
    assignment.territory_id = territory.id
    assignment.person_id = person.id
    assignment.checked_out_at = start
    assignment.completed_at = end
    assignment.notes = notes.strip() or None
    assignment.campaign_id = campaign.id if campaign else None
    assignment.tags = tags
    _commit(db, assignment, actor, "assignment.corrected", reason, before, commit)
    return assignment


def cancel_assignment(db: Session, assignment_id: str, *, actor: User, revision: str, reason: str, commit: bool = True) -> Assignment:
    assignment = _for_change(db, assignment_id, actor, revision, reason)
    if assignment.status == AssignmentStatus.canceled:
        raise ValueError("Assegnazione già annullata")
    active = assignment.recorded_copies
    lock_territories(db, [assignment.territory_id])
    lock_copies(db, [link.copy_id for link in active])
    before = _snapshot(assignment)
    now = datetime.now(timezone.utc)
    for link in active:
        link.voided_at = now
    assignment.status = AssignmentStatus.canceled
    assignment.canceled_at = now
    for notification in db.scalars(select(Notification).where(
        Notification.assignment_id == assignment.id, Notification.resolved_at.is_(None),
    )):
        notification.resolved_at = now
    _commit(db, assignment, actor, "assignment.canceled", reason, before, commit)
    return assignment


def change_return(
    db: Session, assignment_id: str, *, actor: User, revision: str, reason: str,
    copy_kind: CopyKind | None, returned_on: str | None, commit: bool = True,
) -> Assignment:
    if not actor.manages_movements:
        raise PermissionError("Serve l’autorizzazione per correggere un rientro")
    assignment = _for_change(db, assignment_id, actor, revision, reason)
    if assignment.status == AssignmentStatus.canceled:
        raise ValueError("Ripristina l’assegnazione prima di correggere il rientro")
    links = assignment.recorded_copies
    if assignment.completed_at is None:
        raise ValueError("Non risulta un rientro completo")
    active_person = lock_person(db, assignment.person_id)
    lock_territories(db, [assignment.territory_id])
    lock_copies(db, [link.copy_id for link in links])
    start = ensure_utc(assignment.checked_out_at)
    end = _date(returned_on, assignment.completed_at, start=start) if returned_on else None
    if end is None and (not assignment.territory.is_active or not active_person.is_active):
        raise ValueError("Riattiva territorio e fratello prima di annullare il rientro")
    _check_territory(db, assignment, assignment.territory_id, start, end)
    for link in links:
        _check_overlap(db, assignment.id, link.copy_id, start, end)
    before = _snapshot(assignment)
    for link in links:
        link.returned_at = end
    assignment.completed_at = end
    if end is None:
        assignment.closed_by_user_id = None
        assignment.status = AssignmentStatus.open
    action = "assignment.return_corrected" if end else "assignment.return_canceled"
    _commit(db, assignment, actor, action, reason, before, commit)
    return assignment


def restore_assignment(db: Session, assignment_id: str, *, actor: User, revision: str, reason: str, commit: bool = True) -> Assignment:
    if not actor.manages_movements:
        raise PermissionError("Il ripristino richiede l’autorizzazione sui movimenti")
    assignment = _for_change(db, assignment_id, actor, revision, reason)
    if assignment.status != AssignmentStatus.canceled:
        raise ValueError("Sono ripristinabili solo i movimenti annullati")
    active = assignment.recorded_copies
    completed = assignment.completed_at is not None
    person = lock_person(db, assignment.person_id)
    lock_territories(db, [assignment.territory_id])
    active_territory = db.scalar(select(Territory.is_active).where(Territory.id == assignment.territory_id))
    if not completed and (not active_territory or not person.is_active
                          or any(not link.copy.is_active for link in active if link.returned_at is None)):
        raise ValueError("Riattiva territorio, fratello e copie prima di ripristinare l’uscita")
    _check_territory(db, assignment, assignment.territory_id,
                     ensure_utc(assignment.checked_out_at),
                     ensure_utc(assignment.completed_at) if completed else None)
    lock_copies(db, [link.copy_id for link in active])
    for link in active:
        _check_overlap(db, assignment.id, link.copy_id, ensure_utc(link.checked_out_at),
                       ensure_utc(link.returned_at) if link.returned_at else None)
    before = _snapshot(assignment)
    for link in active:
        link.voided_at = None
    assignment.canceled_at = None
    assignment.status = AssignmentStatus.completed if completed else AssignmentStatus.open
    _commit(db, assignment, actor, "assignment.restored", reason, before, commit)
    return assignment
