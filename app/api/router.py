from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, PlainTextResponse
from sqlalchemy import select, text
from sqlalchemy.orm import Session, selectinload

from app import __version__
from app.auth import require_api_user, require_roles
from app.config import get_settings
from app.db import get_db
from app.models import (
    Assignment,
    AssignmentCopy,
    Campaign,
    GenerationMode,
    GenerationRun,
    Notification,
    Person,
    Role,
    Tag,
    Territory,
    TerritoryDocumentVersion,
    TerritoryZone,
    User,
)
from app.schemas import (
    CampaignCreate,
    CampaignStatusUpdate,
    CheckoutRequest,
    GeneratorRunRequest,
    PersonCreate,
    PersonStatusUpdate,
    ReturnRequest,
    TagCreate,
    TerritoryCreate,
    TerritoryZoneAssignment,
    TerritoryZoneCreate,
    TerritoryZoneUpdate,
    UserCreate,
    UserRolesUpdate,
    UserStatusUpdate,
)
from app.services.assignments import AssignmentConflict, checkout, return_assignment
from app.services.availability import availability_report
from app.services.campaigns import create_campaign, create_tag, set_campaign_active
from app.services.catalog import create_person, create_territory, set_person_active
from app.services.circulation import circulation_report
from app.services.exports import circulation_as_csv
from app.services.generator_integration import (
    GeneratorIntegrationError,
    generator_readiness,
    latest_completed_run,
    run_generation,
)
from app.services.territory_zones import assign_territory_zone, create_zone, update_zone
from app.services.users import create_user, set_user_active, set_user_roles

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


def _safe_data_file(value: str | None) -> Path:
    if not value:
        raise HTTPException(status_code=404, detail="File non disponibile")
    path = Path(value).expanduser().resolve()
    root = settings.data_root.expanduser().resolve()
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
            for link in sorted(row.copies, key=lambda item: item.copy.kind.value)
        ],
        "campaign": (
            {"id": row.campaign.id, "name": row.campaign.name} if row.campaign else None
        ),
        "tags": [{"id": tag.id, "name": tag.name} for tag in row.tags],
        "notes": row.notes,
    }


@router.get("/health")
def health(db: Session = Depends(get_db)) -> dict:
    db.execute(text("SELECT 1"))
    return {"status": "ok", "database": "ok"}


@router.get("/version")
def version() -> dict:
    return {"application": settings.app_name, "version": __version__, "api": "v1"}


@router.get("/territories")
def territories(
    db: Session = Depends(get_db),
    user: User = Depends(require_api_user),
) -> list[dict]:
    rows = db.scalars(select(Territory).options(selectinload(Territory.zone)).order_by(Territory.number)).all()
    return [
        {
            "id": row.id,
            "number": row.number,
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
    db: Session = Depends(get_db),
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
    db: Session = Depends(get_db),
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
        "zone": {"id": row.zone.id, "name": row.zone.name},
        "count": len(history),
        "history": [_assignment_history_payload(item) for item in history],
    }


@router.get("/territory-zones")
def territory_zones(
    include_archived: bool = Query(default=False),
    db: Session = Depends(get_db),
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
    db: Session = Depends(get_db),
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
    db: Session = Depends(get_db),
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
    db: Session = Depends(get_db),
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
    db: Session = Depends(get_db),
    user: User = Depends(require_api_user),
) -> dict:
    require_roles(user, "territory_department")
    try:
        row = create_territory(db, payload.number, payload.title, user.id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"id": row.id, "number": row.number}


@router.get("/availability")
def availability(
    db: Session = Depends(get_db),
    user: User = Depends(require_api_user),
) -> dict:
    return availability_report(db)


@router.get("/people")
def people(
    db: Session = Depends(get_db),
    user: User = Depends(require_api_user),
) -> list[dict]:
    rows = db.scalars(select(Person).order_by(Person.display_name)).all()
    return [{"id": row.id, "display_name": row.display_name, "active": row.is_active} for row in rows]


@router.post("/people", status_code=201)
def person_create(
    payload: PersonCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_api_user),
) -> dict:
    require_roles(user, "admin")
    try:
        row = create_person(db, payload.display_name, payload.notes, user.id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"id": row.id, "display_name": row.display_name}


@router.patch("/people/{person_id}")
def person_status(
    person_id: str,
    payload: PersonStatusUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_api_user),
) -> dict:
    require_roles(user, "admin")
    try:
        row = set_person_active(db, person_id=person_id, active=payload.active, actor_user_id=user.id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"id": row.id, "active": row.is_active}


@router.get("/campaigns")
def campaigns(
    db: Session = Depends(get_db),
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
    db: Session = Depends(get_db),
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
    db: Session = Depends(get_db),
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
    db: Session = Depends(get_db),
    user: User = Depends(require_api_user),
) -> list[dict]:
    rows = db.scalars(select(Tag).order_by(Tag.name)).all()
    return [{"id": row.id, "name": row.name} for row in rows]


@router.post("/tags", status_code=201)
def tag_create(
    payload: TagCreate,
    db: Session = Depends(get_db),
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
    db: Session = Depends(get_db),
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
        )
    except AssignmentConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "id": row.id,
        "territory_number": row.territory.number,
        "person": row.person.display_name,
        "copy_kinds": [link.copy.kind.value for link in row.copies],
        "checked_out_at": row.checked_out_at,
    }


@router.post("/assignments/{assignment_id}/return")
def assignment_return(
    assignment_id: str,
    payload: ReturnRequest,
    db: Session = Depends(get_db),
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
    db: Session = Depends(get_db),
    user: User = Depends(require_api_user),
) -> dict:
    return circulation_report(db, as_of=as_of)


@router.get("/circulation/export.csv", response_class=PlainTextResponse)
def circulation_csv(
    as_of: datetime | None = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(require_api_user),
) -> PlainTextResponse:
    content = circulation_as_csv(circulation_report(db, as_of=as_of))
    return PlainTextResponse(
        content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=percorrenza.csv"},
    )


@router.get("/notifications")
def notifications(
    include_resolved: bool = Query(default=False),
    db: Session = Depends(get_db),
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
    db: Session = Depends(get_db),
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
    db: Session = Depends(get_db),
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
    db: Session = Depends(get_db),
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
    db: Session = Depends(get_db),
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
    db: Session = Depends(get_db),
    user: User = Depends(require_api_user),
) -> dict:
    require_roles(user, "admin")
    try:
        row = set_user_active(db, user_id=user_id, active=payload.active, actor_user_id=user.id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"id": row.id, "active": row.is_active}


@router.get("/generator/status")
def generator_status(
    db: Session = Depends(get_db),
    user: User = Depends(require_api_user),
) -> dict:
    require_roles(user, "territory_department")
    latest = latest_completed_run(db)
    return {
        "configuration": generator_readiness(),
        "latest_completed_run": _run_payload(latest) if latest else None,
    }


@router.get("/generator/runs")
def generator_runs(
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(require_api_user),
) -> list[dict]:
    require_roles(user, "territory_department")
    rows = db.scalars(select(GenerationRun).order_by(GenerationRun.started_at.desc()).limit(limit)).all()
    return [_run_payload(row) for row in rows]


@router.post("/generator/sync")
def generator_sync(
    payload: GeneratorRunRequest,
    db: Session = Depends(get_db),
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
    db: Session = Depends(get_db),
    user: User = Depends(require_api_user),
):
    require_roles(user, "territory_department")
    run = latest_completed_run(db)
    path = _safe_data_file(run.global_map_path if run else None)
    return FileResponse(path, media_type="text/html; charset=utf-8", filename="mappa_territori.html")


@router.get("/territories/{territory_id}/map")
def territory_map(
    territory_id: str,
    db: Session = Depends(get_db),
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
    path = _safe_data_file(document.map_path if document else None)
    return FileResponse(path, media_type="text/html; charset=utf-8")
