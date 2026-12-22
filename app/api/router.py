from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse, Response
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, selectinload

from app import __version__
from app.auth import require_api_user, require_roles
from app.config import get_settings
from app.control_db import ControlSessionLocal
from app.control_models import Congregation, CongregationStatus
from app.db import SessionLocal
from app.db import get_db
from app.models import (
    Assignment,
    AssignmentCopy,
    Campaign,
    CatalogImportMode,
    CatalogRevision,
    CatalogRevisionStatus,
    CopyKind,
    GenerationMode,
    GenerationRun,
    Notification,
    Person,
    Role,
    Tag,
    Territory,
    TerritoryAsset,
    TerritoryAssetKind,
    TerritoryShareLink,
    TerritoryBook,
    TerritoryDocumentVersion,
    TerritoryZone,
    User,
)
from app.schemas import (
    CampaignCreate,
    CatalogPublishRequest,
    CatalogRevisionCreate,
    CampaignStatusUpdate,
    CheckoutRequest,
    MovementChangeRequest,
    GeneratorRunRequest,
    ManualTerritoryCreate,
    PersonCreate,
    PersonStatusUpdate,
    ReturnRequest,
    TagCreate,
    TerritoryCreate,
    TerritoryMetadataUpdate,
    TerritoryNavigationUpdate,
    TerritoryShareCreate,
    TenantConfigurationUpdate,
    TerritoryZoneAssignment,
    TerritoryZoneCreate,
    TerritoryZoneUpdate,
    UserCreate,
    UserRolesUpdate,
    UserStatusUpdate,
)
from app.services.assignment_corrections import (
    assignment_revision, cancel_assignment, change_return, correct_assignment, restore_assignment,
)
from app.services.assignments import AssignmentConflict, checkout, return_assignment
from app.services.availability import availability_report
from app.services.campaigns import create_campaign, create_tag, set_campaign_active
from app.services.catalog import create_person, create_territory, set_person_active, update_person
from app.services.catalog_imports import (
    CatalogImportError,
    active_revision,
    cancel_revision,
    create_manual_territory,
    create_revision,
    create_share_link,
    publish_revision,
    replace_territory_asset,
    revoke_share_link,
    rollback_revision,
    store_upload,
    update_territory_metadata,
    update_territory_navigation,
    validate_revision,
)
from app.services.circulation import circulation_report
from app.services.exports import circulation_as_csv, circulation_as_json, circulation_as_pdf
from app.services.search import global_search
from app.services.search_exports import search_payload
from app.services.generator_integration import (
    GeneratorIntegrationError,
    generator_readiness,
    latest_completed_run,
    run_generation,
)
from app.services.territory_zones import assign_territory_zone, create_zone, update_zone
from app.services.tenant_configuration import effective_map_links, effective_overdue_months, update_tenant_configuration
from app.services.users import create_user, set_user_active, set_user_roles
from app.tenant_context import current_congregation_slug
from app.tenancy import current_tenant_data_root, tenant_data_root_for_session

def get_api_db(request: Request, _user: User = Depends(require_api_user)):
    yield from get_db(request)


router = APIRouter(prefix="/api/v1", tags=["api"])
settings = get_settings()


def _generator_error(exc: GeneratorIntegrationError) -> HTTPException:
    return HTTPException(status_code=409, detail={"code": exc.code, "message": str(exc)})


def _run_payload(run: GenerationRun) -> dict:
    return {
        "id": run.id,
        "status": run.status.value,
        "mode": run.mode.value,
        "generator_version": run.generator_version,
        "source_path": run.source_path,
        "source_fingerprint": run.source_fingerprint,
        "started_at": run.started_at,
        "completed_at": run.completed_at,
        "report": run.report,
        "error_message": run.error_message,
    }


def _safe_data_file(value: str | None, db: Session | None = None) -> Path:
    if not value:
        raise HTTPException(status_code=404, detail="File non disponibile")
    path = Path(value).expanduser().resolve()
    root = tenant_data_root_for_session(db).expanduser().resolve()
    try:
        path.relative_to(root)
    except ValueError as exc:
        raise HTTPException(status_code=403, detail="Percorso file non autorizzato") from exc
    if not path.is_file():
        raise HTTPException(status_code=404, detail="File non trovato")
    return path


def _assignment_history_payload(row: Assignment) -> dict:
    return {
        "id": row.id,
        "territory_id": row.territory_id,
        "revision": assignment_revision(row),
        "person": {"id": row.person.id, "display_name": row.person.display_name},
        "checked_out_at": row.checked_out_at,
        "completed_at": row.completed_at,
        "status": row.status.value,
        "copies": [
            {
                "kind": link.copy.kind.value,
                "checked_out_at": link.checked_out_at,
                "returned_at": link.returned_at,
            }
            for link in sorted(row.recorded_copies, key=lambda item: item.copy.kind.value)
        ],
        "campaign": (
            {"id": row.campaign.id, "name": row.campaign.name} if row.campaign else None
        ),
        "tags": [{"id": tag.id, "name": tag.name} for tag in row.tags],
        "notes": row.notes,
    }


@router.get("/health")
def health(request: Request) -> dict:
    worker = getattr(request.app.state, "queue_worker", None)
    queue_worker = "ok" if worker and worker.healthy else "unavailable"
    if settings.multi_tenant_enabled:
        with ControlSessionLocal() as control:
            control.execute(text("SELECT 1"))
            active = control.scalar(
                select(func.count()).select_from(Congregation).where(Congregation.status == CongregationStatus.active)
            ) or 0
        return {"status": "ok", "control_database": "ok", "active_congregations": int(active), "queue_worker": queue_worker}
    with SessionLocal() as db:
        db.execute(text("SELECT 1"))
    return {"status": "ok", "database": "ok", "queue_worker": queue_worker}


@router.get("/version")
def version() -> dict:
    return {"application": settings.app_name, "version": __version__, "api": "v1"}




@router.get("/update-status")
def update_status() -> dict:
    return {
        "application": settings.app_name,
        "version": __version__,
        "check_seconds": settings.update_check_seconds,
        "reload_required": True,
    }


@router.get("/search")
def search(
    q: str = Query(default="", max_length=200),
    zone_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
    book: TerritoryBook = Query(default=TerritoryBook.ordinary),
    limit_per_group: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    results = global_search(
        db, query=q, zone_id=zone_id, status=status, book=book, limit_per_group=limit_per_group,
        include_addresses=user.has_role("admin", "territory_department"),
    )
    return search_payload(results)


@router.get("/territories")
def territories(
    book: TerritoryBook = Query(default=TerritoryBook.ordinary),
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> list[dict]:
    rows = db.scalars(
        select(Territory)
        .options(selectinload(Territory.zone))
        .where(Territory.book == book)
        .order_by(Territory.number)
    ).all()
    return [
        {
            "id": row.id,
            "number": row.number,
            "book": row.book.value,
            "title": row.title,
            "zone": {"id": row.zone.id, "name": row.zone.name},
            "active": row.is_active,
            "families": row.family_count,
            "addresses": row.address_count,
            "quality": row.quality,
            "source_status": row.source_status,
            "route_km": row.route_km,
            "walking_diameter_km": row.walking_diameter_km,
            "generation_run_id": row.source_generation_run_id,
        }
        for row in rows
    ]


@router.get("/territories/{territory_id}")
def territory_detail(
    territory_id: str,
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    require_roles(user, "territory_department")
    row = db.scalar(
        select(Territory)
        .options(
            selectinload(Territory.zone),
            selectinload(Territory.addresses),
            selectinload(Territory.documents),
            selectinload(Territory.assignments).selectinload(Assignment.person),
            selectinload(Territory.assignments).selectinload(Assignment.campaign),
            selectinload(Territory.assignments).selectinload(Assignment.tags),
            selectinload(Territory.assignments).selectinload(Assignment.copies).selectinload(AssignmentCopy.copy),
        )
        .where(Territory.id == territory_id)
    )
    if not row:
        raise HTTPException(status_code=404, detail="Territorio non trovato")
    return {
        "id": row.id,
        "number": row.number,
        "book": row.book.value,
        "title": row.title,
        "zone": {"id": row.zone.id, "name": row.zone.name},
        "families": row.family_count,
        "address_count": row.address_count,
        "quality": row.quality,
        "source_status": row.source_status,
        "route_km": row.route_km,
        "walking_diameter_km": row.walking_diameter_km,
        "history": [
            _assignment_history_payload(item)
            for item in sorted(row.assignments, key=lambda item: item.checked_out_at, reverse=True)
        ],
        "addresses": [
            {
                "sequence": item.sequence,
                "zone": item.zone,
                "street": item.street,
                "civic": item.civic,
                "full_address": item.full_address,
                "families": item.families,
                "has_porter": item.has_porter,
                "latitude": item.latitude,
                "longitude": item.longitude,
                "geocoding": item.geocoding,
            }
            for item in row.addresses
        ],
    }


@router.get("/territories/{territory_id}/history")
def territory_history(
    territory_id: str,
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    row = db.scalar(
        select(Territory)
        .options(
            selectinload(Territory.zone),
            selectinload(Territory.assignments).selectinload(Assignment.person),
            selectinload(Territory.assignments).selectinload(Assignment.campaign),
            selectinload(Territory.assignments).selectinload(Assignment.tags),
            selectinload(Territory.assignments).selectinload(Assignment.copies).selectinload(AssignmentCopy.copy),
        )
        .where(Territory.id == territory_id)
    )
    if not row:
        raise HTTPException(status_code=404, detail="Territorio non trovato")
    history = sorted(row.assignments, key=lambda item: item.checked_out_at, reverse=True)
    return {
        "territory_id": row.id,
        "territory_number": row.number,
        "book": row.book.value,
        "zone": {"id": row.zone.id, "name": row.zone.name},
        "count": len(history),
        "history": [_assignment_history_payload(item) for item in history],
    }


@router.get("/territory-zones")
def territory_zones(
    include_archived: bool = Query(default=False),
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> list[dict]:
    statement = select(TerritoryZone).order_by(TerritoryZone.name)
    if not include_archived:
        statement = statement.where(TerritoryZone.is_active.is_(True))
    rows = db.scalars(statement).all()
    return [{"id": row.id, "name": row.name, "active": row.is_active} for row in rows]


@router.post("/territory-zones", status_code=201)
def territory_zone_create(
    payload: TerritoryZoneCreate,
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    require_roles(user, "admin")
    try:
        row = create_zone(db, name=payload.name, actor_user_id=user.id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"id": row.id, "name": row.name, "active": row.is_active}


@router.patch("/territory-zones/{zone_id}")
def territory_zone_update(
    zone_id: str,
    payload: TerritoryZoneUpdate,
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    require_roles(user, "admin")
    try:
        row = update_zone(
            db,
            zone_id=zone_id,
            name=payload.name,
            active=payload.active,
            actor_user_id=user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"id": row.id, "name": row.name, "active": row.is_active}


@router.patch("/territories/{territory_id}/zone")
def territory_zone_assign(
    territory_id: str,
    payload: TerritoryZoneAssignment,
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    require_roles(user, "admin")
    try:
        row = assign_territory_zone(
            db,
            territory_id=territory_id,
            zone_id=payload.zone_id,
            actor_user_id=user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {
        "id": row.id,
        "number": row.number,
        "zone": {"id": row.zone.id, "name": row.zone.name},
    }


@router.post("/territories", status_code=201)
def territory_create(
    payload: TerritoryCreate,
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    require_roles(user, "territory_department")
    try:
        row = create_territory(db, payload.number, payload.title, user.id, payload.book)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"id": row.id, "number": row.number, "book": row.book.value}


@router.post(
    "/territories/manual",
    status_code=201,
    openapi_extra={"x-required-roles": ["admin"]},
    summary="Crea un territorio manuale o speciale",
)
def territory_manual_create(
    payload: ManualTerritoryCreate,
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    require_roles(user, "admin")
    try:
        row = create_manual_territory(
            db,
            book=TerritoryBook(payload.book),
            number=payload.number,
            zone_name=payload.zone_name,
            title=payload.title,
            notes=payload.notes,
            actor_user_id=user.id,
            is_special=payload.is_special,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail={"code": "territory_manual_create_failed", "message": str(exc)}) from exc
    return {
        "id": row.id, "number": row.number, "book": row.book.value,
        "title": row.title, "active": row.is_active, "special": row.is_special,
    }


@router.patch(
    "/territories/{territory_id}",
    openapi_extra={"x-required-roles": ["admin"]},
    summary="Modifica metadati operativi del territorio",
)
def territory_metadata_update(
    territory_id: str,
    payload: TerritoryMetadataUpdate,
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    require_roles(user, "admin")
    try:
        row = update_territory_metadata(
            db,
            territory_id,
            actor_user_id=user.id,
            title=payload.title,
            notes=payload.notes,
            is_active=payload.active,
            is_special=payload.special,
            clear_title_override=payload.clear_title_override,
            clear_active_override=payload.clear_active_override,
            clear_special_override=payload.clear_special_override,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail={"code": "territory_update_failed", "message": str(exc)}) from exc
    return {
        "id": row.id, "number": row.number, "book": row.book.value,
        "title": row.title, "notes": row.notes, "active": row.is_active,
        "special": row.is_special, "manual_overrides": row.manual_overrides,
    }


@router.post(
    "/territories/{territory_id}/assets/{kind}",
    status_code=201,
    openapi_extra={"x-required-roles": ["admin"]},
    summary="Sostituisce un'immagine, PDF o Excel territoriale",
)
def territory_asset_replace(
    territory_id: str,
    kind: TerritoryAssetKind,
    file: UploadFile = File(...),
    download_allowed: bool = True,
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    require_roles(user, "admin")
    try:
        asset = replace_territory_asset(
            db,
            territory_id,
            kind=kind,
            source=file.file,
            original_name=file.filename or "asset",
            actor_user_id=user.id,
            download_allowed=download_allowed,
            settings=settings,
        )
    except (CatalogImportError, ValueError) as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": getattr(exc, "code", "territory_asset_rejected"), "message": str(exc)},
        ) from exc
    return {
        "id": asset.id, "kind": asset.kind.value, "version": asset.version,
        "mime_type": asset.mime_type, "size_bytes": asset.size_bytes,
        "sha256": asset.sha256, "download_allowed": asset.download_allowed,
    }


@router.get("/availability")
def availability(
    book: TerritoryBook = Query(default=TerritoryBook.ordinary),
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    return availability_report(db, book=book)


@router.get("/people")
def people(
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> list[dict]:
    rows = db.scalars(select(Person).order_by(Person.display_name)).all()
    return [{"id": row.id, "display_name": row.display_name, "active": row.is_active} for row in rows]


@router.post("/people", status_code=201)
def person_create(
    payload: PersonCreate,
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    if not user.manages_people:
        raise HTTPException(status_code=403, detail="Serve l’autorizzazione per gestire i fratelli")
    try:
        row = create_person(db, payload.display_name, payload.notes, user.id, allow_homonym=payload.confirm_homonym)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"id": row.id, "display_name": row.display_name}


@router.patch("/people/{person_id}")
def person_status(
    person_id: str,
    payload: PersonStatusUpdate,
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    if not user.manages_people:
        raise HTTPException(status_code=403, detail="Serve l’autorizzazione per gestire i fratelli")
    try:
        row = set_person_active(db, person_id=person_id, active=payload.active, actor_user_id=user.id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"id": row.id, "active": row.is_active}


@router.put("/people/{person_id}")
def person_update(person_id: str, payload: PersonCreate, db: Session = Depends(get_api_db),
                  user: User = Depends(require_api_user)) -> dict:
    if not user.manages_people:
        raise HTTPException(status_code=403, detail="Serve l’autorizzazione per gestire i fratelli")
    try:
        row = update_person(db, person_id, display_name=payload.display_name, notes=payload.notes or "",
                            actor_user_id=user.id, allow_homonym=payload.confirm_homonym)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"id": row.id, "display_name": row.display_name}


@router.get("/campaigns")
def campaigns(
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> list[dict]:
    rows = db.scalars(select(Campaign).order_by(Campaign.name)).all()
    return [
        {
            "id": row.id,
            "name": row.name,
            "description": row.description,
            "active": row.is_active,
            "starts_at": row.starts_at,
            "ends_at": row.ends_at,
        }
        for row in rows
    ]


@router.post("/campaigns", status_code=201)
def campaign_create(
    payload: CampaignCreate,
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    require_roles(user, "admin")
    try:
        row = create_campaign(
            db,
            name=payload.name,
            description=payload.description,
            starts_at=payload.starts_at,
            ends_at=payload.ends_at,
            actor_user_id=user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"id": row.id, "name": row.name}


@router.patch("/campaigns/{campaign_id}")
def campaign_status(
    campaign_id: str,
    payload: CampaignStatusUpdate,
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    require_roles(user, "admin")
    try:
        row = set_campaign_active(db, campaign_id=campaign_id, active=payload.active, actor_user_id=user.id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"id": row.id, "active": row.is_active}


@router.get("/tags")
def tags(
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> list[dict]:
    rows = db.scalars(select(Tag).order_by(Tag.name)).all()
    return [{"id": row.id, "name": row.name} for row in rows]


@router.post("/tags", status_code=201)
def tag_create(
    payload: TagCreate,
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    require_roles(user, "admin")
    try:
        row = create_tag(db, name=payload.name, actor_user_id=user.id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"id": row.id, "name": row.name}


@router.post("/assignments", status_code=201)
def assignment_checkout(
    payload: CheckoutRequest,
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    require_roles(user, "operator", "territory_department")
    try:
        row = checkout(
            db,
            territory_id=payload.territory_id,
            person_id=payload.person_id,
            copy_kinds=payload.copy_kinds,
            checked_out_at=payload.checked_out_at,
            actor_user_id=user.id,
            notes=payload.notes,
            campaign_id=payload.campaign_id,
            tag_ids=payload.tag_ids,
            reject_history_overlap=True,
        )
    except AssignmentConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "id": row.id,
        "territory_number": row.territory.number,
        "book": row.territory.book.value,
        "person": row.person.display_name,
        "copy_kinds": [link.copy.kind.value for link in row.copies],
        "checked_out_at": row.checked_out_at,
    }


@router.post("/assignments/{assignment_id}/change")
def assignment_change(assignment_id: str, payload: MovementChangeRequest, db: Session = Depends(get_api_db),
                      user: User = Depends(require_api_user)) -> dict:
    require_roles(user, "operator")
    if db.get(Assignment, assignment_id) is None:
        raise HTTPException(status_code=404, detail="Assegnazione non trovata")
    expected = {"actor": user, "revision": payload.revision, "reason": payload.reason}
    try:
        if payload.action == "correct":
            row = correct_assignment(db, assignment_id, **expected, person_id=payload.person_id,
                                     territory_id=payload.territory_id, copy_kinds=[CopyKind(kind) for kind in payload.copy_kinds],
                                     checked_out_on=payload.checked_out_on, returned_on=payload.returned_on,
                                     notes=payload.notes, campaign_id=payload.campaign_id, tag_ids=payload.tag_ids)
        elif payload.action in {"cancel", "restore"}:
            if not payload.confirm:
                raise ValueError("Conferma esplicitamente l’operazione")
            change = cancel_assignment if payload.action == "cancel" else restore_assignment
            row = change(db, assignment_id, **expected)
        else:
            if (payload.action == "undo_return" and not payload.confirm) or (
                payload.action == "return_date" and not payload.returned_on
            ):
                raise ValueError("Completa i dati della correzione del rientro")
            row = change_return(db, assignment_id, **expected, copy_kind=CopyKind(payload.copy_kind) if payload.copy_kind else None,
                                returned_on=payload.returned_on if payload.action == "return_date" else None)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _assignment_history_payload(row)


@router.post("/assignments/{assignment_id}/return")
def assignment_return(
    assignment_id: str,
    payload: ReturnRequest,
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    require_roles(user, "operator", "territory_department")
    try:
        row = return_assignment(
            db,
            assignment_id=assignment_id,
            returned_at=payload.returned_at,
            actor_user_id=user.id,
            copy_kinds=payload.copy_kinds,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"id": row.id, "completed_at": row.completed_at, "status": row.status.value}


@router.get("/circulation")
def circulation(
    as_of: datetime | None = Query(default=None),
    zone_id: str | None = Query(default=None),
    include_inactive: bool = Query(default=False),
    book: TerritoryBook = Query(default=TerritoryBook.ordinary),
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    return circulation_report(
        db,
        as_of=as_of,
        zone_id=zone_id,
        include_inactive=include_inactive,
        book=book,
    )


@router.get("/circulation/export.csv", response_class=PlainTextResponse)
def circulation_csv(
    as_of: datetime | None = Query(default=None),
    zone_id: str | None = Query(default=None),
    include_inactive: bool = Query(default=False),
    book: TerritoryBook = Query(default=TerritoryBook.ordinary),
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> PlainTextResponse:
    report = circulation_report(
        db,
        as_of=as_of,
        zone_id=zone_id,
        include_inactive=include_inactive,
        book=book,
    )
    return PlainTextResponse(
        circulation_as_csv(report),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename=percorrenza-{book.value}.csv"},
    )


@router.get("/circulation/export.json", response_class=PlainTextResponse)
def circulation_json(
    as_of: datetime | None = Query(default=None),
    zone_id: str | None = Query(default=None),
    include_inactive: bool = Query(default=False),
    book: TerritoryBook = Query(default=TerritoryBook.ordinary),
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> PlainTextResponse:
    report = circulation_report(
        db,
        as_of=as_of,
        zone_id=zone_id,
        include_inactive=include_inactive,
        book=book,
    )
    return PlainTextResponse(
        circulation_as_json(report),
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename=percorrenza-{book.value}.json"},
    )


@router.get("/circulation/export.pdf")
def circulation_pdf(
    as_of: datetime | None = Query(default=None),
    zone_id: str | None = Query(default=None),
    include_inactive: bool = Query(default=False),
    book: TerritoryBook = Query(default=TerritoryBook.ordinary),
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> Response:
    report = circulation_report(
        db,
        as_of=as_of,
        zone_id=zone_id,
        include_inactive=include_inactive,
        book=book,
    )
    content = circulation_as_pdf(report, timezone_name=settings.app_timezone)
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=percorrenza-{book.value}.pdf"},
    )


@router.get("/notifications")
def notifications(
    include_resolved: bool = Query(default=False),
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> list[dict]:
    statement = select(Notification).where(Notification.user_id == user.id)
    if not include_resolved:
        statement = statement.where(Notification.resolved_at.is_(None))
    rows = db.scalars(statement.order_by(Notification.created_at.desc())).all()
    return [
        {
            "id": row.id,
            "kind": row.kind,
            "message": row.message,
            "created_at": row.created_at,
            "read_at": row.read_at,
            "resolved_at": row.resolved_at,
            "assignment_id": row.assignment_id,
        }
        for row in rows
    ]


@router.post("/notifications/{notification_id}/read")
def notification_read(
    notification_id: str,
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    row = db.scalar(
        select(Notification).where(Notification.id == notification_id, Notification.user_id == user.id)
    )
    if not row:
        raise HTTPException(status_code=404, detail="Notifica non trovata")
    row.read_at = row.read_at or datetime.now(timezone.utc)
    db.commit()
    return {"id": row.id, "read_at": row.read_at}


@router.get("/users")
def users(
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> list[dict]:
    require_roles(user, "admin")
    rows = db.scalars(select(User).options(selectinload(User.roles)).order_by(User.username)).all()
    return [
        {
            "id": row.id,
            "username": row.username,
            "email": row.email,
            "active": row.is_active,
            "roles": sorted(role.name for role in row.roles),
        }
        for row in rows
    ]


@router.post("/users", status_code=201)
def user_create(
    payload: UserCreate,
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    require_roles(user, "admin")
    try:
        row = create_user(
            db,
            username=payload.username,
            password=payload.password,
            email=payload.email,
            role_names=list(payload.roles),
            actor_user_id=user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"id": row.id, "username": row.username}


@router.patch("/users/{user_id}/roles")
def user_roles(
    user_id: str,
    payload: UserRolesUpdate,
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    require_roles(user, "admin")
    try:
        row = set_user_roles(db, user_id=user_id, role_names=list(payload.roles), actor_user_id=user.id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"id": row.id, "roles": sorted(role.name for role in row.roles)}


@router.patch("/users/{user_id}/status")
def user_status(
    user_id: str,
    payload: UserStatusUpdate,
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    require_roles(user, "admin")
    try:
        row = set_user_active(db, user_id=user_id, active=payload.active, actor_user_id=user.id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"id": row.id, "active": row.is_active}


@router.get("/maps")
def map_links(
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    require_roles(user, "territory_department")
    latest = latest_completed_run(db)
    ordinary = active_revision(db, TerritoryBook.ordinary)
    commercial = active_revision(db, TerritoryBook.commercial)
    my_maps_general_url, my_maps_commercial_url = effective_map_links(db)
    return {
        "google_my_maps_general": my_maps_general_url,
        "google_my_maps_commercial": my_maps_commercial_url,
        "overdue_months": effective_overdue_months(db),
        "ordinary_catalog_map_url": None,
        "commercial_catalog_map_url": None,
        # Campi storici mantenuti per compatibilità con client v0.9.x.
        "generated_html_available": bool(
            (ordinary and ordinary.global_map_path)
            or (commercial and commercial.global_map_path)
            or (latest and latest.global_map_path)
        ),
        "generated_html_path": latest.global_map_path if latest else None,
        "legacy_generated_html_available": bool(latest and latest.global_map_path),
    }


@router.patch(
    "/maps/settings",
    summary="Aggiorna configurazione locale della congregazione",
    openapi_extra={"x-required-roles": ["congregation_admin"]},
)
def map_settings_update(
    payload: TenantConfigurationUpdate,
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    require_roles(user, "admin")
    try:
        row = update_tenant_configuration(
            db,
            actor_user_id=user.id,
            my_maps_general_url=payload.my_maps_general_url,
            my_maps_commercial_url=payload.my_maps_commercial_url,
            overdue_months=payload.overdue_months,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": "invalid_tenant_configuration", "message": str(exc)}) from exc
    return {
        "google_my_maps_general": row.my_maps_general_url,
        "google_my_maps_commercial": row.my_maps_commercial_url,
        "overdue_months": row.overdue_months,
    }


@router.get("/generator/status")
def generator_status(
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    require_roles(user, "territory_department")
    latest = latest_completed_run(db)
    return {
        "configuration": generator_readiness(tenant_slug=db.info.get("congregation_slug")),
        "latest_completed_run": _run_payload(latest) if latest else None,
    }


@router.get("/generator/runs")
def generator_runs(
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> list[dict]:
    require_roles(user, "territory_department")
    rows = db.scalars(select(GenerationRun).order_by(GenerationRun.started_at.desc()).limit(limit)).all()
    return [_run_payload(row) for row in rows]


@router.post("/generator/sync")
def generator_sync(
    payload: GeneratorRunRequest,
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    require_roles(user, "territory_department")
    try:
        run, changed = run_generation(
            db,
            actor_user_id=user.id,
            mode=GenerationMode(payload.mode),
            if_changed=payload.if_changed,
            force=payload.force,
        )
    except GeneratorIntegrationError as exc:
        raise _generator_error(exc) from exc
    return {"changed": changed, "run": _run_payload(run)}


@router.get("/generator/map")
def generator_map(
    book: TerritoryBook = Query(default=TerritoryBook.ordinary),
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
):
    require_roles(user, "territory_department")
    revision = active_revision(db, book)
    if revision and revision.global_map_path:
        path = _safe_data_file(revision.global_map_path, db)
    else:
        run = latest_completed_run(db)
        path = _safe_data_file(run.global_map_path if run else None, db)
    return FileResponse(path, media_type="text/html; charset=utf-8", filename=f"mappa_territori_{book.value}.html")


@router.get("/territories/{territory_id}/map")
def territory_map(
    territory_id: str,
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
):
    require_roles(user, "territory_department")
    document = db.scalar(
        select(TerritoryDocumentVersion)
        .where(
            TerritoryDocumentVersion.territory_id == territory_id,
            TerritoryDocumentVersion.is_published.is_(True),
        )
        .order_by(TerritoryDocumentVersion.version.desc())
    )
    path = _safe_data_file(document.map_path if document else None, db)
    return FileResponse(path, media_type="text/html; charset=utf-8")


def _catalog_error(exc: CatalogImportError) -> HTTPException:
    status_code = 422 if exc.code in {"CATALOG_VALIDATION_FAILED", "CATALOG_FILE_REJECTED"} else 409
    return HTTPException(status_code=status_code, detail={"code": exc.code.casefold(), "message": str(exc)})


def _revision_payload(row: CatalogRevision) -> dict:
    return {
        "id": row.id,
        "book": row.book.value,
        "label": row.label,
        "source_type": row.source_type.value,
        "mode": row.import_mode.value,
        "status": row.status.value,
        "parent_revision_id": row.parent_revision_id,
        "created_at": row.created_at,
        "validated_at": row.validated_at,
        "published_at": row.published_at,
        "counts": {
            "territories": row.territory_count,
            "addresses": row.address_count,
            "families": row.family_count,
            "blocking_errors": row.blocking_error_count,
            "warnings": row.warning_count,
        },
        "hashes": {
            "workbook": row.workbook_sha256,
            "map": row.map_sha256,
            "media": row.media_archive_sha256,
        },
        "validation": row.validation_report or {},
        "diff": row.diff_report or {},
    }


@router.post(
    "/catalog-imports",
    status_code=201,
    summary="Crea una sessione di importazione",
    description="Crea uno staging isolato. Ruolo richiesto: admin.",
    openapi_extra={"x-required-roles": ["admin"]},
)
def catalog_import_create(
    payload: CatalogRevisionCreate,
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    require_roles(user, "admin")
    try:
        row = create_revision(
            db,
            book=TerritoryBook(payload.book),
            mode=CatalogImportMode(payload.mode),
            label=payload.label,
            actor_user_id=user.id,
        )
    except CatalogImportError as exc:
        raise _catalog_error(exc) from exc
    return _revision_payload(row)


@router.post(
    "/catalog-imports/{revision_id}/files",
    summary="Carica i file della revisione",
    description="Carica Excel, mappa HTML e immagini/PDF/ZIP in quarantena. Ruolo richiesto: admin.",
    openapi_extra={"x-required-roles": ["admin"]},
)
def catalog_import_files(
    revision_id: str,
    workbook: UploadFile | None = File(default=None),
    map_html: UploadFile | None = File(default=None),
    media: list[UploadFile] = File(default=[]),
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    require_roles(user, "admin")
    row = db.get(CatalogRevision, revision_id)
    if not row:
        raise HTTPException(status_code=404, detail={"code": "catalog_revision_not_found", "message": "Revisione non trovata"})
    if row.status not in {CatalogRevisionStatus.staging, CatalogRevisionStatus.failed}:
        raise HTTPException(status_code=409, detail={"code": "catalog_revision_locked", "message": "La revisione non accetta altri file"})
    uploaded: list[dict] = []
    try:
        if workbook:
            item = store_upload(row, source=workbook.file, original_name=workbook.filename or "territori.xlsx", role="workbook")
            uploaded.append({"role": "workbook", "name": item.original_name, "sha256": item.sha256, "size": item.size_bytes})
        if map_html:
            item = store_upload(row, source=map_html.file, original_name=map_html.filename or "mappa.html", role="map")
            uploaded.append({"role": "map", "name": item.original_name, "sha256": item.sha256, "size": item.size_bytes})
        for upload in media:
            item = store_upload(row, source=upload.file, original_name=upload.filename or "media", role="media")
            uploaded.append({"role": "media", "name": item.original_name, "sha256": item.sha256, "size": item.size_bytes})
        db.commit()
    except CatalogImportError as exc:
        db.rollback()
        raise _catalog_error(exc) from exc
    return {"revision_id": row.id, "uploaded": uploaded}


@router.post(
    "/catalog-imports/{revision_id}/validate",
    summary="Valida una revisione",
    description="Esegue parsing, controlli di sicurezza e confronto senza modificare il catalogo attivo. Ruoli: admin, territory_department.",
    openapi_extra={"x-required-roles": ["admin", "territory_department"]},
)
def catalog_import_validate(
    revision_id: str,
    require_media: bool = Query(default=True),
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    require_roles(user, "territory_department")
    try:
        row = validate_revision(db, revision_id, actor_user_id=user.id, require_media=require_media)
    except CatalogImportError as exc:
        raise _catalog_error(exc) from exc
    return _revision_payload(row)


@router.get(
    "/catalog-imports/{revision_id}/preview",
    summary="Anteprima della revisione",
    openapi_extra={"x-required-roles": ["admin", "territory_department"]},
)
def catalog_import_preview(
    revision_id: str,
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    require_roles(user, "territory_department")
    row = db.get(CatalogRevision, revision_id)
    if not row:
        raise HTTPException(status_code=404, detail={"code": "catalog_revision_not_found", "message": "Revisione non trovata"})
    return _revision_payload(row)


@router.post(
    "/catalog-imports/{revision_id}/publish",
    summary="Pubblica una revisione validata",
    description="Richiede conferma esplicita e pubblica in modo transazionale. Ruolo richiesto: admin.",
    openapi_extra={"x-required-roles": ["admin"]},
)
def catalog_import_publish(
    revision_id: str,
    payload: CatalogPublishRequest,
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    require_roles(user, "admin")
    try:
        row = publish_revision(db, revision_id, actor_user_id=user.id, confirmed=payload.confirmed)
    except CatalogImportError as exc:
        raise _catalog_error(exc) from exc
    return _revision_payload(row)


@router.get(
    "/catalog-revisions",
    summary="Elenca le revisioni dei cataloghi",
    openapi_extra={"x-required-roles": ["admin", "territory_department"]},
)
def catalog_revisions(
    book: TerritoryBook | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> list[dict]:
    require_roles(user, "territory_department")
    statement = select(CatalogRevision).order_by(CatalogRevision.created_at.desc()).limit(limit)
    if book:
        statement = statement.where(CatalogRevision.book == book)
    return [_revision_payload(row) for row in db.scalars(statement).all()]


@router.get(
    "/catalog-revisions/{revision_id}/diff",
    summary="Mostra le differenze della revisione",
    openapi_extra={"x-required-roles": ["admin", "territory_department"]},
)
def catalog_revision_diff(
    revision_id: str,
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    require_roles(user, "territory_department")
    row = db.get(CatalogRevision, revision_id)
    if not row:
        raise HTTPException(status_code=404, detail={"code": "catalog_revision_not_found", "message": "Revisione non trovata"})
    return {"revision_id": row.id, "diff": row.diff_report or {}}


@router.patch(
    "/territories/{territory_id}/navigation",
    summary="Imposta il punto di partenza",
    openapi_extra={"x-required-roles": ["admin"]},
)
def territory_navigation_update(
    territory_id: str,
    payload: TerritoryNavigationUpdate,
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    require_roles(user, "admin")
    try:
        territory = update_territory_navigation(
            db, territory_id, latitude=payload.latitude, longitude=payload.longitude,
            address=payload.address, actor_user_id=user.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail={"code": "territory_not_found", "message": str(exc)}) from exc
    return {"id": territory.id, "latitude": territory.start_latitude, "longitude": territory.start_longitude, "address": territory.start_address, "source": territory.start_source}


@router.post(
    "/territories/{territory_id}/share-links",
    status_code=201,
    summary="Crea un link temporaneo protetto",
    openapi_extra={"x-required-roles": ["admin", "territory_department"]},
)
def territory_share_create(
    territory_id: str,
    payload: TerritoryShareCreate,
    request: Request,
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    require_roles(user, "territory_department")
    try:
        row, token = create_share_link(
            db,
            territory_id=territory_id,
            actor_user_id=user.id,
            duration_hours=payload.duration_hours,
            content_mode=payload.content_mode,
            download_allowed=payload.download_allowed,
            include_addresses=payload.include_addresses,
            max_accesses=payload.max_accesses,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": "share_link_invalid", "message": str(exc)}) from exc
    slug = current_congregation_slug()
    path = f"/c/{slug}/territories/share/{token}" if settings.multi_tenant_enabled and slug else f"/territories/share/{token}"
    return {"id": row.id, "url": str(request.base_url).rstrip("/") + path, "expires_at": row.expires_at, "download_allowed": row.download_allowed}


@router.get(
    "/territories/{territory_id}/assets/{kind}",
    summary="Scarica un asset territoriale",
    openapi_extra={"x-required-roles": ["admin", "territory_department"]},
)
def territory_asset_download(
    territory_id: str,
    kind: TerritoryAssetKind,
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
):
    require_roles(user, "territory_department")
    asset = db.scalar(select(TerritoryAsset).where(TerritoryAsset.territory_id == territory_id, TerritoryAsset.kind == kind, TerritoryAsset.is_published.is_(True)).order_by(TerritoryAsset.created_at.desc()))
    path = _safe_data_file(asset.storage_path if asset else None, db)
    return FileResponse(path, media_type=asset.mime_type, filename=asset.original_name)


@router.post(
    "/catalog-imports/{revision_id}/cancel",
    summary="Annulla una sessione di importazione",
    openapi_extra={"x-required-roles": ["admin"]},
)
def catalog_import_cancel(
    revision_id: str,
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    require_roles(user, "admin")
    try:
        row = cancel_revision(db, revision_id, actor_user_id=user.id)
    except CatalogImportError as exc:
        raise _catalog_error(exc) from exc
    return _revision_payload(row)


@router.post(
    "/catalog-revisions/{revision_id}/rollback",
    summary="Ripristina una revisione storica",
    description="Ripristina dati, documenti e asset della revisione selezionata. Ruolo richiesto: admin.",
    openapi_extra={"x-required-roles": ["admin"]},
)
def catalog_revision_rollback(
    revision_id: str,
    payload: CatalogPublishRequest,
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    require_roles(user, "admin")
    try:
        row = rollback_revision(db, revision_id, actor_user_id=user.id, confirmed=payload.confirmed)
    except CatalogImportError as exc:
        raise _catalog_error(exc) from exc
    return _revision_payload(row)


@router.get(
    "/territories/{territory_id}/share-links",
    summary="Elenca i link temporanei del territorio",
    openapi_extra={"x-required-roles": ["admin", "territory_department"]},
)
def territory_share_links(
    territory_id: str,
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> list[dict]:
    require_roles(user, "territory_department")
    rows = db.scalars(
        select(TerritoryShareLink)
        .where(TerritoryShareLink.territory_id == territory_id)
        .order_by(TerritoryShareLink.created_at.desc())
    ).all()
    return [
        {
            "id": row.id,
            "token_prefix": row.token_prefix,
            "content_mode": row.content_mode,
            "expires_at": row.expires_at,
            "revoked_at": row.revoked_at,
            "access_count": row.access_count,
            "max_accesses": row.max_accesses,
            "download_allowed": row.download_allowed,
            "include_addresses": row.include_addresses,
        }
        for row in rows
    ]


@router.delete(
    "/territories/{territory_id}/share-links/{share_id}",
    summary="Revoca un link temporaneo",
    openapi_extra={"x-required-roles": ["admin", "territory_department"]},
)
def territory_share_revoke(
    territory_id: str,
    share_id: str,
    db: Session = Depends(get_api_db),
    user: User = Depends(require_api_user),
) -> dict:
    require_roles(user, "territory_department")
    row = db.get(TerritoryShareLink, share_id)
    if not row or row.territory_id != territory_id:
        raise HTTPException(status_code=404, detail={"code": "share_link_not_found", "message": "Link non trovato"})
    revoke_share_link(db, share_id, actor_user_id=user.id)
    return {"id": row.id, "revoked": True, "revoked_at": row.revoked_at}
