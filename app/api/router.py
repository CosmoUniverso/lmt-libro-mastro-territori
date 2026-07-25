from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, PlainTextResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app import __version__
from app.auth import require_api_user, require_roles
from app.db import get_db
from app.models import (
    Assignment,
    GenerationMode,
    GenerationRun,
    Person,
    Territory,
    TerritoryAddress,
    TerritoryDocumentVersion,
    User,
)
from app.schemas import CheckoutRequest, GeneratorRunRequest, PersonCreate, ReturnRequest, TerritoryCreate
from app.services.assignments import AssignmentConflict, checkout, return_assignment
from app.services.catalog import create_person, create_territory
from app.services.circulation import circulation_report
from app.services.exports import circulation_as_csv
from app.services.generator_integration import (
    GeneratorIntegrationError,
    generator_readiness,
    latest_completed_run,
    run_generation,
)

router = APIRouter(prefix="/api/v1", tags=["api"])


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


@router.get("/health")
def health() -> dict:
    return {"status": "ok"}


@router.get("/version")
def version() -> dict:
    return {"application": "LMT - Libro Mastro Territori", "version": __version__, "api": "v1"}


@router.get("/territories")
def territories(
    db: Session = Depends(get_db),
    user: User = Depends(require_api_user),
) -> list[dict]:
    rows = db.scalars(select(Territory).order_by(Territory.number)).all()
    return [
        {
            "id": row.id,
            "number": row.number,
            "title": row.title,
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
        .options(selectinload(Territory.addresses), selectinload(Territory.documents))
        .where(Territory.id == territory_id)
    )
    if not row:
        raise HTTPException(status_code=404, detail="Territorio non trovato")
    return {
        "id": row.id,
        "number": row.number,
        "title": row.title,
        "families": row.family_count,
        "address_count": row.address_count,
        "quality": row.quality,
        "source_status": row.source_status,
        "route_km": row.route_km,
        "walking_diameter_km": row.walking_diameter_km,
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
    if not run or not run.global_map_path:
        raise HTTPException(status_code=404, detail="Mappa non disponibile")
    path = Path(run.global_map_path)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="File mappa non trovato")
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
    if not document or not document.map_path or not Path(document.map_path).is_file():
        raise HTTPException(status_code=404, detail="Mappa non disponibile")
    return FileResponse(Path(document.map_path), media_type="text/html; charset=utf-8")
