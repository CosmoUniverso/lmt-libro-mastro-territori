from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import hmac
import json
import logging
from threading import Event, Thread
from time import monotonic
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError

from app import TENANT_SCHEMA_REVISION
from app.config import get_settings
from app.control_db import ControlSessionLocal
from app.control_models import Congregation, CongregationStatus, GlobalUser, UserCongregationMembership
from app.db import SessionLocal
from app.models import Assignment, AssignmentStatus, CopyKind, Territory, TerritoryBook, User
from app.operation_models import QueuedOperation, SyncState
from app.services.assignment_corrections import cancel_assignment, can_correct, change_return, correct_assignment, restore_assignment
from app.services.assignments import AssignmentConflict, checkout, return_assignment
from app.services.catalog import PersonConflict, create_person, set_person_active, territory_revision, update_person
from app.services.catalog_imports import update_territory_metadata
from app.services.people_import import MAX_ROWS, MAX_TEXT, import_review
from app.services.territory_zones import assign_territory_zone
from app.services.write_coordinator import LOCAL_SCOPE, WriterBusy, writer_scope
from app.tenancy import tenant_registry
from app.timeutils import parse_operation_date


PROTOCOL = 1
ACTIVE = ("received", "processing", "retry")
MAX_PENDING = 256
MAX_ACTOR = 32
log = logging.getLogger("lmt.queue")


class OperationError(Exception):
    def __init__(self, status, code, message):
        self.status = status
        self.code = code
        self.message = message


class CommandRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    protocol: Literal[1]
    id: UUID
    generation: UUID
    scope: str = Field(min_length=64, max_length=64)
    resource_id: UUID


class MovementRequest(CommandRequest):
    kind: Literal["checkout", "return"]
    book: TerritoryBook
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    person_id: UUID | None = None
    campaign_id: UUID | None = None
    tags: list[UUID] = Field(default_factory=list, max_length=30)
    expected_checkout: str | None = Field(default=None, max_length=40)
    expected_latest_checkout: str | None = Field(default=None, max_length=40)

    @model_validator(mode="after")
    def validate_kind(self):
        if self.kind == "checkout" and (not self.person_id or self.expected_checkout is not None):
            raise ValueError("Seleziona un fratello per l’assegnazione")
        if self.kind == "return" and (self.person_id or self.campaign_id or self.tags or not self.expected_checkout
                                      or self.expected_latest_checkout is not None):
            raise ValueError("Seleziona l’assegnazione da restituire")
        return self


class HistoryRequest(CommandRequest):
    kind: Literal["history"]
    action: Literal["correct", "cancel", "restore", "return_date", "undo_return"]
    book: TerritoryBook
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")
    reason: str = Field(min_length=5, max_length=500)
    person_id: UUID | None = None
    territory_id: UUID | None = None
    campaign_id: UUID | None = None
    copy_kinds: list[CopyKind] = Field(default_factory=list, max_length=2)
    copy_kind: CopyKind | None = None
    tags: list[UUID] = Field(default_factory=list, max_length=30)
    checked_out_on: str = Field(default="", max_length=10)
    returned_on: str = Field(default="", max_length=10)
    notes: str = Field(default="", max_length=4000)
    confirm: bool = False

    @model_validator(mode="after")
    def validate_action(self):
        if self.action in {"cancel", "restore", "undo_return"} and not self.confirm:
            raise ValueError("Conferma esplicitamente l’operazione")
        if self.action == "correct" and not (self.person_id and self.checked_out_on and self.copy_kinds):
            raise ValueError("Completa i dati della correzione")
        if self.action == "return_date" and not self.returned_on:
            raise ValueError("Completa la data del rientro")
        return self


class PersonRequest(CommandRequest):
    kind: Literal["person"]
    action: Literal["create", "edit", "status"]
    revision: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    display_name: str = Field(default="", max_length=200)
    notes: str = Field(default="", max_length=4000)
    homonym: bool = False
    active: bool | None = None

    @model_validator(mode="after")
    def validate_action(self):
        if self.action != "create" and self.revision is None:
            raise ValueError("Aggiorna l’anagrafica prima di modificare il nominativo")
        if self.action in {"create", "edit"} and not self.display_name.strip():
            raise ValueError("Nome obbligatorio")
        if self.action == "status" and self.active is None:
            raise ValueError("Indica lo stato del nominativo")
        return self


class TerritoryRequest(CommandRequest):
    kind: Literal["territory"]
    action: Literal["metadata", "zone"]
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")
    title: str = Field(default="", max_length=200)
    notes: str = Field(default="", max_length=4000)
    active: bool = False
    special: bool = False
    zone_id: UUID | None = None

    @model_validator(mode="after")
    def validate_action(self):
        if self.action == "zone" and self.zone_id is None:
            raise ValueError("Scegli una zona")
        if self.action == "metadata" and not self.title.strip():
            raise ValueError("Il titolo non può essere vuoto")
        return self


class PeopleImportRequest(CommandRequest):
    kind: Literal["people_import"]
    expected: str = Field(pattern=r"^[a-f0-9]{64}$")
    names: list[str] = Field(max_length=MAX_ROWS)
    excluded: list[int] = Field(default_factory=list, max_length=MAX_ROWS)
    homonyms: list[int] = Field(default_factory=list, max_length=MAX_ROWS)

    @model_validator(mode="after")
    def validate_rows(self):
        if sum(map(len, self.names)) > MAX_TEXT or any(
                not 1 <= index <= len(self.names) for index in self.excluded + self.homonyms):
            raise ValueError("Dimensioni o selezioni dell’elenco non valide")
        return self


def _permitted(actor, kind, payload):
    if not actor or not actor.is_active or actor.must_change_password:
        return False
    if kind == "person":
        return actor.manages_people
    if kind in {"territory", "people_import"}:
        return not actor.territory_light and actor.has_role("admin")
    if kind == "history":
        return (not actor.territory_light and actor.has_role("admin", "operator")
                and (payload["action"] in {"correct", "cancel"} or actor.manages_movements))
    return actor.can_operate_desk and not (actor.territory_light and (payload.get("campaign_id") or payload.get("tags")))


def utcnow():
    return datetime.now(timezone.utc)


def _aware(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def scope_for(db, actor_id, secret):
    congregation = db.info.get("congregation_id", LOCAL_SCOPE)
    return hmac.digest(secret.encode(), f"queue:{congregation}:{actor_id}".encode(), "sha256").hex()


def serialize(row):
    return {"id": row.operation_id, "kind": row.kind, "resource_id": row.resource_id,
            "status": row.status, "attempts": row.attempts, "received_at": _aware(row.received_at).isoformat(),
            "finished_at": _aware(row.finished_at).isoformat() if row.finished_at else None,
            "error_code": row.error_code, "message": row.message, "result": row.result}


def receive(db, actor, item, secret):
    payload = item.model_dump(mode="json", exclude={"scope", "id", "generation", "kind", "resource_id", "protocol"})
    if not _permitted(actor, item.kind, payload):
        raise OperationError(403, "forbidden", "Operazione riservata a un altro ruolo")
    if not item.scope.isascii() or not hmac.compare_digest(item.scope, scope_for(db, actor.id, secret)):
        raise OperationError(403, "wrong_account", "La richiesta appartiene a un altro account")
    _check_membership(db, actor.id)
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SET LOCAL lock_timeout = '2s'"))
        db.execute(text("SELECT pg_advisory_xact_lock(718830671)"))
    else:
        db.execute(text("BEGIN IMMEDIATE"))
    state = db.get(SyncState, 1)
    if state.generation != str(item.generation):
        raise OperationError(409, "generation_changed", "Dati ripristinati. Chiedi una verifica prima di inviare di nuovo")
    operation_id = str(item.id)
    comparable = [item.kind, str(item.resource_id), payload]
    fingerprint = sha256(json.dumps(comparable, sort_keys=True).encode()).hexdigest()
    previous = db.scalar(select(QueuedOperation).where(QueuedOperation.operation_id == operation_id))
    if previous:
        if previous.actor_id != actor.id:
            raise OperationError(404, "not_found", "Operazione non trovata")
        if previous.fingerprint != fingerprint or previous.generation != state.generation:
            raise OperationError(409, "idempotency_mismatch", "Identificativo già usato per una richiesta diversa")
        return previous
    if item.kind == "history":
        _history_target(db, actor, str(item.resource_id), payload)
    pending = select(func.count()).select_from(QueuedOperation).where(QueuedOperation.status.in_(ACTIVE))
    if db.scalar(pending) >= MAX_PENDING or db.scalar(pending.where(QueuedOperation.actor_id == actor.id)) >= MAX_ACTOR:
        raise OperationError(429, "queue_full", "Ci sono molte richieste in attesa. Riprova tra poco")
    if item.kind == "people_import" and db.scalar(pending.where(QueuedOperation.kind == item.kind)):
        raise OperationError(429, "queue_busy", "Un’importazione è già in lavorazione. Riprova dopo il suo esito")
    # Limit new submissions independently of how quickly they are completed.
    recent = db.scalar(select(func.count()).select_from(QueuedOperation).where(
        QueuedOperation.actor_id == actor.id, QueuedOperation.received_at >= utcnow() - timedelta(minutes=1)))
    if recent >= 60:
        raise OperationError(429, "queue_full", "Troppe richieste ravvicinate. Riprova tra poco")
    row = QueuedOperation(operation_id=operation_id, actor_id=actor.id, kind=item.kind,
                          resource_id=str(item.resource_id), fingerprint=fingerprint,
                          generation=state.generation, parameters=payload, received_at=utcnow(), status="received")
    db.add(row)
    db.commit()
    return row


def own_operation(db, operation_id, actor_id, lock=False):
    query = select(QueuedOperation).where(QueuedOperation.operation_id == operation_id, QueuedOperation.actor_id == actor_id)
    row = db.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise OperationError(404, "not_found", "Operazione non trovata")
    return row


def cancel(db, operation_id, actor_id):
    if db.get_bind().dialect.name == "sqlite":
        db.execute(text("BEGIN IMMEDIATE"))
    row = own_operation(db, operation_id, actor_id, lock=True)
    if row.status == "cancelled":
        return row
    if row.status not in {"received", "retry"}:
        raise OperationError(409, "already_processing", "La richiesta è in lavorazione o è già conclusa")
    _finish(row, "cancelled", None, "Richiesta annullata")
    db.commit()
    return row


def _check_membership(db, actor_id):
    tenant_id = db.info.get("congregation_id")
    if tenant_id:
        with ControlSessionLocal() as control:
            member = control.scalar(select(UserCongregationMembership).join(GlobalUser).where(
                UserCongregationMembership.local_user_id == actor_id,
                UserCongregationMembership.congregation_id == tenant_id,
                UserCongregationMembership.is_active.is_(True),
                GlobalUser.is_active.is_(True), GlobalUser.must_change_password.is_(False)))
        if not member:
            raise OperationError(403, "permission_revoked", "L’account non può più operare in questa congregazione")


def _authorized_actor(db, row):
    actor = db.get(User, row.actor_id)
    if not _permitted(actor, row.kind, row.parameters):
        raise OperationError(403, "permission_revoked", "L’account non può più eseguire questa operazione")
    _check_membership(db, actor.id)
    return actor


def _finish(row, status, code, message, result=None):
    row.status = status
    row.error_code = code
    row.message = message
    row.result = result
    row.finished_at = utcnow()
    row.parameters = {}


def _history_target(db, actor, resource_id, payload):
    assignment = db.get(Assignment, resource_id)
    if not assignment or assignment.territory.book != TerritoryBook(payload["book"]):
        raise OperationError(404, "not_found", "Assegnazione non trovata nel libro")
    author = db.get(User, assignment.created_by_user_id) if assignment.created_by_user_id else None
    if not can_correct(actor, assignment, author):
        raise OperationError(403, "forbidden", "Serve l’autorizzazione per correggere questo movimento")
    return assignment


def _apply_history(db, actor, resource_id, payload):
    _history_target(db, actor, resource_id, payload)
    common = dict(actor=actor, revision=payload["revision"], reason=payload["reason"], commit=False)
    action = payload["action"]
    try:
        if action == "correct":
            movement = correct_assignment(
                db, resource_id, **common, person_id=payload["person_id"],
                territory_id=payload["territory_id"] or "", notes=payload["notes"],
                copy_kinds=[CopyKind(kind) for kind in payload["copy_kinds"]],
                checked_out_on=payload["checked_out_on"], returned_on=payload["returned_on"],
                campaign_id=payload["campaign_id"] or "", tag_ids=payload["tags"],
            )
        elif action in {"return_date", "undo_return"}:
            movement = change_return(
                db, resource_id, **common, copy_kind=CopyKind(payload["copy_kind"]) if payload["copy_kind"] else None,
                returned_on=payload["returned_on"] if action == "return_date" else None,
            )
        else:
            change = cancel_assignment if action == "cancel" else restore_assignment
            movement = change(db, resource_id, **common)
    except PermissionError as error:
        raise OperationError(403, "permission_revoked", str(error)) from error
    return {"assignment_id": movement.id, "territory_id": movement.territory_id}


def _apply_person(db, actor, resource_id, payload):
    common = dict(actor_user_id=actor.id, commit=False)
    action = payload["action"]
    if action == "create":
        person = create_person(db, payload["display_name"], payload["notes"] or None, **common,
                               allow_homonym=payload["homonym"])
    elif action == "edit":
        person = update_person(db, resource_id, display_name=payload["display_name"], notes=payload["notes"],
                               expected=payload["revision"], allow_homonym=payload["homonym"], **common)
    else:
        person = set_person_active(db, person_id=resource_id, active=payload["active"],
                                   expected=payload["revision"], **common)
    return {"person_id": person.id}


def _apply_territory(db, actor, resource_id, payload):
    territory = db.scalar(select(Territory).where(Territory.id == resource_id).with_for_update())
    if territory is None:
        raise OperationError(404, "not_found", "Territorio non trovato")
    if territory_revision(territory) != payload["revision"]:
        raise OperationError(409, "conflict", "Il territorio è cambiato. Controlla i valori prima di riprovare")
    if payload["action"] == "zone":
        assign_territory_zone(db, territory_id=resource_id, zone_id=payload["zone_id"],
                              actor_user_id=actor.id, commit=False)
    else:
        update_territory_metadata(db, resource_id, actor_user_id=actor.id, title=payload["title"],
                                  notes=payload["notes"], is_active=payload["active"],
                                  is_special=payload["special"], commit=False)
    return {"territory_id": territory.id}


def _apply_movement(db, actor, row, payload):
    book = TerritoryBook(payload["book"])
    if row.kind == "checkout":
        observed = payload.get("expected_latest_checkout")
        if observed is not None:
            latest = db.scalar(select(func.max(Assignment.checked_out_at)).where(
                Assignment.territory_id == row.resource_id, Assignment.status != AssignmentStatus.canceled))
            expected = _aware(datetime.fromisoformat(observed)) if observed else None
            if (latest and _aware(latest)) != expected:
                raise AssignmentConflict("Lo storico del territorio è cambiato. Verifica la disponibilità e riprova")
        return checkout(db, territory_id=row.resource_id, person_id=payload["person_id"],
                        copy_kinds=["physical"], checked_out_at=parse_operation_date(payload["date"]),
                        actor_user_id=actor.id, book=book, campaign_id=payload["campaign_id"],
                        tag_ids=payload["tags"], reject_history_overlap=True, commit=False)
    assignment = db.get(Assignment, row.resource_id)
    if not assignment or assignment.territory.book != book or assignment.completed_at is not None:
        raise AssignmentConflict("Assegnazione già chiusa o modificata. Verifica il territorio")
    if _aware(assignment.checked_out_at) != _aware(datetime.fromisoformat(payload["expected_checkout"])):
        raise AssignmentConflict("La data di uscita è cambiata. Verifica il territorio")
    return return_assignment(db, assignment_id=assignment.id, actor_user_id=actor.id, commit=False,
                             returned_at=parse_operation_date(payload["date"], not_before=assignment.checked_out_at))


def _apply(db, row):
    if db.get(SyncState, 1).generation != row.generation:
        raise OperationError(409, "generation_changed", "Dati ripristinati. Verifica il movimento prima di ripeterlo")
    actor = _authorized_actor(db, row)
    payload = row.parameters
    if row.kind == "person":
        return _apply_person(db, actor, row.resource_id, payload)
    if row.kind == "territory":
        return _apply_territory(db, actor, row.resource_id, payload)
    if row.kind == "people_import":
        try:
            report = import_review(db, payload["names"], set(payload["excluded"]), set(payload["homonyms"]),
                                   payload["expected"], actor_id=actor.id, commit=False)
        except ValueError as error:
            raise OperationError(409, "conflict", str(error)) from error
        return {"report": report}
    if row.kind == "history":
        return _apply_history(db, actor, row.resource_id, payload)
    movement = _apply_movement(db, actor, row, payload)
    return {"assignment_id": movement.id, "territory_id": movement.territory_id}


def process_next(db):
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SET LOCAL lock_timeout = '3s'"))
    else:
        db.execute(text("BEGIN IMMEDIATE"))
    row = db.scalar(select(QueuedOperation).where(QueuedOperation.status.in_(ACTIVE))
                    .order_by(QueuedOperation.sequence).limit(1).with_for_update())
    if row is None or (row.available_at and _aware(row.available_at) > utcnow()):
        return False
    if row.attempts >= 3:
        _finish(row, "failed", "attempts_exhausted", "Operazione interrotta più volte. Verifica e invia una nuova richiesta")
        db.commit()
        return True
    row.status = "processing"
    row.attempts += 1
    row.started_at = utcnow()
    db.commit()
    try:
        if db.get_bind().dialect.name == "postgresql":
            db.execute(text("SET LOCAL statement_timeout = '15s'"))
            db.execute(text("SET LOCAL lock_timeout = '3s'"))
        with db.begin_nested():
            result = _apply(db, row)
            _finish(row, "confirmed", None, "Operazione confermata", result)
        db.commit()
    except (OperationError, ValueError) as error:
        db.rollback()
        if isinstance(error, OperationError):
            _finish(row, "conflict" if error.status == 409 else "failed", error.code, error.message)
        else:
            conflict = isinstance(error, (AssignmentConflict, PersonConflict))
            _finish(row, "conflict" if conflict else "failed", "conflict" if conflict else "invalid_operation", str(error))
        db.commit()
    except DBAPIError:
        db.rollback()
        persisted = db.scalar(select(QueuedOperation).where(QueuedOperation.sequence == row.sequence)
                              .with_for_update().execution_options(populate_existing=True))
        # A connection failure can arrive after PostgreSQL has committed both the movement and its receipt.
        if persisted and persisted.status == "processing":
            persisted.status = "retry"
            persisted.available_at = utcnow() + timedelta(seconds=2 ** persisted.attempts)
            persisted.error_code = "database_retry"
            persisted.message = "Database temporaneamente occupato. Riprovando"
            db.commit()
    return True


class QueueWorker:
    def __init__(self):
        self.stopping = Event()
        self.heartbeat = 0.0
        self.latest_error = {}
        self.thread = Thread(target=self._run, name="lmt-queue", daemon=True)

    @property
    def healthy(self):
        return self.thread.is_alive() and monotonic() - self.heartbeat < 6 and not self.latest_error

    def start(self):
        self.thread.start()

    def stop(self):
        self.stopping.set()
        self.thread.join(timeout=20)

    def _tick(self, tenant_id):
        try:
            for _ in range(8):
                if self.stopping.is_set():
                    break
                with writer_scope(tenant_id, wait=0):
                    source = SessionLocal() if tenant_id == LOCAL_SCOPE else tenant_registry.session(tenant_id)
                    with source as db:
                        if not process_next(db):
                            break
            return True
        except WriterBusy:
            return None
        except Exception as error:
            # SQL statements and payloads may contain sensitive values.
            log.warning("Controllo coda interrotto: %s", type(error).__name__)
            return False

    def _run(self):
        settings = get_settings()
        with ThreadPoolExecutor(max_workers=4, thread_name_prefix="lmt-movement") as pool:
            running = {}
            tenants = []
            scanned = -60.0
            while not self.stopping.is_set():
                try:
                    if monotonic() - scanned > 2:
                        if settings.multi_tenant_enabled:
                            with ControlSessionLocal() as db:
                                tenants = list(db.scalars(select(Congregation.id).where(
                                    Congregation.status == CongregationStatus.active,
                                    Congregation.schema_version == TENANT_SCHEMA_REVISION)))
                        else:
                            tenants = [LOCAL_SCOPE]
                        scanned = monotonic()
                        self.latest_error.pop("registry", None)
                    for tenant_id, task in list(running.items()):
                        if task.done():
                            outcome = task.result()
                            if outcome is True:
                                self.latest_error.pop(tenant_id, None)
                            elif outcome is False:
                                self.latest_error[tenant_id] = True
                            del running[tenant_id]
                    for tenant_id in set(self.latest_error) - set(tenants):
                        self.latest_error.pop(tenant_id, None)
                    for tenant_id in tenants:
                        if tenant_id not in running:
                            running[tenant_id] = pool.submit(self._tick, tenant_id)
                    self.heartbeat = monotonic()
                except Exception as error:
                    self.latest_error["registry"] = True
                    log.warning("Elenco code non disponibile: %s", type(error).__name__)
                self.stopping.wait(.35)
