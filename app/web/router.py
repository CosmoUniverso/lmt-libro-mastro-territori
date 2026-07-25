from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.auth import current_web_user
from app.db import get_db
from app.models import (
    Assignment,
    AssignmentCopy,
    AssignmentStatus,
    GenerationMode,
    GenerationRun,
    Person,
    Territory,
    TerritoryDocumentVersion,
    User,
)
from app.security import verify_password
from app.services.assignments import AssignmentConflict, checkout, return_assignment
from app.services.catalog import create_person
from app.services.circulation import circulation_report
from app.services.exports import circulation_as_csv, circulation_as_json
from app.services.generator_integration import (
    GeneratorIntegrationError,
    generator_readiness,
    latest_completed_run,
    run_generation,
)

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


def _render(request: Request, template: str, context: dict, user: User | None = None):
    return templates.TemplateResponse(
        request=request,
        name=template,
        context={"user": user, **context},
    )


def _require_user(user: User | None) -> User:
    if not user:
        raise HTTPException(status_code=401)
    return user


def _require_map_role(user: User) -> None:
    if not user.has_role("admin", "territory_department"):
        raise HTTPException(status_code=403)


@router.get("/", response_class=HTMLResponse)
def index(user: User | None = Depends(current_web_user)):
    return RedirectResponse("/dashboard" if user else "/login", status_code=303)


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, user: User | None = Depends(current_web_user)):
    if user:
        return RedirectResponse("/dashboard", status_code=303)
    return _render(request, "login.html", {"error": None})


@router.post("/login", response_class=HTMLResponse)
def login(
    request: Request,
    username: str = Form(),
    password: str = Form(),
    db: Session = Depends(get_db),
):
    user = db.scalar(select(User).where(User.username == username, User.is_active.is_(True)))
    if not user or not verify_password(user.password_hash, password):
        return _render(request, "login.html", {"error": "Credenziali non valide"})
    request.session["user_id"] = user.id
    user.last_login_at = datetime.now().astimezone()
    db.commit()
    return RedirectResponse("/dashboard", status_code=303)


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=303)


@router.get("/dashboard", response_class=HTMLResponse)
def dashboard(
    request: Request,
    error: str | None = None,
    user: User | None = Depends(current_web_user),
    db: Session = Depends(get_db),
):
    user = _require_user(user)
    people = db.scalars(select(Person).where(Person.is_active.is_(True)).order_by(Person.display_name)).all()
    territories = db.scalars(
        select(Territory)
        .options(selectinload(Territory.copies))
        .where(Territory.is_active.is_(True))
        .order_by(Territory.number)
    ).all()
    active = db.scalars(
        select(Assignment)
        .options(
            selectinload(Assignment.territory),
            selectinload(Assignment.person),
            selectinload(Assignment.copies).selectinload(AssignmentCopy.copy),
        )
        .where(Assignment.status == AssignmentStatus.open)
        .order_by(Assignment.checked_out_at)
    ).all()
    busy_copy_ids = {link.copy_id for assignment in active for link in assignment.copies if link.returned_at is None}
    territory_cards = []
    for territory in territories:
        states = {copy.kind.value: (copy.id not in busy_copy_ids) for copy in territory.copies}
        territory_cards.append({"territory": territory, "states": states})
    return _render(
        request,
        "dashboard.html",
        {
            "people": people,
            "territory_cards": territory_cards,
            "active_assignments": active,
            "error": error,
            "now_local": datetime.now().strftime("%Y-%m-%dT%H:%M"),
            "can_view_maps": user.has_role("admin", "territory_department"),
        },
        user,
    )


@router.post("/assignments/checkout")
def checkout_form(
    territory_id: str = Form(),
    person_id: str = Form(),
    support: str = Form(),
    checked_out_at: str = Form(),
    notes: str = Form(default=""),
    user: User | None = Depends(current_web_user),
    db: Session = Depends(get_db),
):
    user = _require_user(user)
    if not user.has_role("admin", "operator", "territory_department"):
        raise HTTPException(status_code=403)
    kinds = [support] if support != "both" else ["physical", "digital"]
    try:
        checkout(
            db,
            territory_id=territory_id,
            person_id=person_id,
            copy_kinds=kinds,
            checked_out_at=datetime.fromisoformat(checked_out_at).astimezone(),
            actor_user_id=user.id,
            notes=notes or None,
        )
    except (ValueError, AssignmentConflict) as exc:
        return RedirectResponse(f"/dashboard?error={quote(str(exc))}", status_code=303)
    return RedirectResponse("/dashboard", status_code=303)


@router.post("/assignments/{assignment_id}/return")
def return_form(
    assignment_id: str,
    returned_at: str = Form(),
    user: User | None = Depends(current_web_user),
    db: Session = Depends(get_db),
):
    user = _require_user(user)
    if not user.has_role("admin", "operator", "territory_department"):
        raise HTTPException(status_code=403)
    try:
        return_assignment(
            db,
            assignment_id=assignment_id,
            returned_at=datetime.fromisoformat(returned_at).astimezone(),
            actor_user_id=user.id,
        )
    except ValueError as exc:
        return RedirectResponse(f"/dashboard?error={quote(str(exc))}", status_code=303)
    return RedirectResponse("/dashboard", status_code=303)


@router.get("/circulation", response_class=HTMLResponse)
def circulation_page(
    request: Request,
    user: User | None = Depends(current_web_user),
    db: Session = Depends(get_db),
):
    user = _require_user(user)
    report = circulation_report(db)
    return _render(request, "circulation.html", {"report": report}, user)


@router.get("/circulation/export.csv", response_class=PlainTextResponse)
def circulation_export_csv(
    user: User | None = Depends(current_web_user),
    db: Session = Depends(get_db),
):
    _require_user(user)
    return PlainTextResponse(
        circulation_as_csv(circulation_report(db)),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=percorrenza.csv"},
    )


@router.get("/circulation/export.json", response_class=PlainTextResponse)
def circulation_export_json(
    user: User | None = Depends(current_web_user),
    db: Session = Depends(get_db),
):
    _require_user(user)
    return PlainTextResponse(
        circulation_as_json(circulation_report(db)),
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=percorrenza.json"},
    )


@router.get("/people", response_class=HTMLResponse)
def people_page(
    request: Request,
    error: str | None = None,
    user: User | None = Depends(current_web_user),
    db: Session = Depends(get_db),
):
    user = _require_user(user)
    people = db.scalars(select(Person).order_by(Person.display_name)).all()
    return _render(request, "people.html", {"people": people, "error": error}, user)


@router.post("/people")
def people_add(
    display_name: str = Form(),
    notes: str = Form(default=""),
    user: User | None = Depends(current_web_user),
    db: Session = Depends(get_db),
):
    user = _require_user(user)
    if not user.has_role("admin"):
        raise HTTPException(status_code=403)
    try:
        create_person(db, display_name, notes or None, user.id)
    except ValueError as exc:
        return RedirectResponse(f"/people?error={quote(str(exc))}", status_code=303)
    return RedirectResponse("/people", status_code=303)


@router.get("/generator", response_class=HTMLResponse)
def generator_page(
    request: Request,
    error: str | None = None,
    message: str | None = None,
    user: User | None = Depends(current_web_user),
    db: Session = Depends(get_db),
):
    user = _require_user(user)
    _require_map_role(user)
    runs = db.scalars(select(GenerationRun).order_by(GenerationRun.started_at.desc()).limit(20)).all()
    latest = latest_completed_run(db)
    return _render(
        request,
        "generator.html",
        {
            "configuration": generator_readiness(),
            "runs": runs,
            "latest": latest,
            "error": error,
            "message": message,
        },
        user,
    )


@router.post("/generator/sync")
def generator_sync_form(
    if_changed: bool = Form(default=False),
    force: bool = Form(default=False),
    user: User | None = Depends(current_web_user),
    db: Session = Depends(get_db),
):
    user = _require_user(user)
    _require_map_role(user)
    try:
        run, changed = run_generation(
            db,
            actor_user_id=user.id,
            mode=GenerationMode.bootstrap_reset,
            if_changed=if_changed,
            force=force,
        )
    except GeneratorIntegrationError as exc:
        return RedirectResponse(f"/generator?error={quote(str(exc))}", status_code=303)
    message = (
        f"Generazione completata: {run.report.get('territories', 0)} territori aggiornati."
        if changed
        else "Nessuna modifica rilevata nel censimento o nei file del generatore."
    )
    return RedirectResponse(f"/generator?message={quote(message)}", status_code=303)


@router.get("/generator/map")
def generator_map_page(
    user: User | None = Depends(current_web_user),
    db: Session = Depends(get_db),
):
    user = _require_user(user)
    _require_map_role(user)
    run = latest_completed_run(db)
    if not run or not run.global_map_path:
        raise HTTPException(status_code=404)
    path = Path(run.global_map_path)
    if not path.is_file():
        raise HTTPException(status_code=404)
    return FileResponse(path, media_type="text/html; charset=utf-8")


@router.get("/territories/{territory_id}", response_class=HTMLResponse)
def territory_detail_page(
    territory_id: str,
    request: Request,
    user: User | None = Depends(current_web_user),
    db: Session = Depends(get_db),
):
    user = _require_user(user)
    _require_map_role(user)
    territory = db.scalar(
        select(Territory)
        .options(selectinload(Territory.addresses), selectinload(Territory.documents))
        .where(Territory.id == territory_id)
    )
    if not territory:
        raise HTTPException(status_code=404)
    document = next((item for item in sorted(territory.documents, key=lambda row: row.version, reverse=True) if item.is_published), None)
    return _render(
        request,
        "territory_detail.html",
        {"territory": territory, "document": document},
        user,
    )


@router.get("/territories/{territory_id}/map")
def territory_map_page(
    territory_id: str,
    user: User | None = Depends(current_web_user),
    db: Session = Depends(get_db),
):
    user = _require_user(user)
    _require_map_role(user)
    document = db.scalar(
        select(TerritoryDocumentVersion)
        .where(
            TerritoryDocumentVersion.territory_id == territory_id,
            TerritoryDocumentVersion.is_published.is_(True),
        )
        .order_by(TerritoryDocumentVersion.version.desc())
    )
    if not document or not document.map_path or not Path(document.map_path).is_file():
        raise HTTPException(status_code=404)
    return FileResponse(Path(document.map_path), media_type="text/html; charset=utf-8")


@router.get("/territories/{territory_id}/table")
def territory_table_download(
    territory_id: str,
    user: User | None = Depends(current_web_user),
    db: Session = Depends(get_db),
):
    user = _require_user(user)
    _require_map_role(user)
    territory = db.get(Territory, territory_id)
    document = db.scalar(
        select(TerritoryDocumentVersion)
        .where(
            TerritoryDocumentVersion.territory_id == territory_id,
            TerritoryDocumentVersion.is_published.is_(True),
        )
        .order_by(TerritoryDocumentVersion.version.desc())
    )
    if not territory or not document or not document.table_path or not Path(document.table_path).is_file():
        raise HTTPException(status_code=404)
    return FileResponse(
        Path(document.table_path),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=f"territorio_{territory.number:03d}.xlsx",
    )
