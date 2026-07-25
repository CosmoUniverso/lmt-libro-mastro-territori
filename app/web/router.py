from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from dateutil.relativedelta import relativedelta
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.auth import current_web_user
from app.config import get_settings
from app.csrf import ensure_csrf_token, validate_csrf_token
from app.db import get_db
from app.login_guard import login_guard
from app.models import (
    Assignment,
    AssignmentCopy,
    AssignmentStatus,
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
from app.security import verify_password
from app.services.assignments import AssignmentConflict, checkout, return_assignment
from app.services.availability import availability_report
from app.services.campaigns import create_campaign, create_tag, set_campaign_active
from app.services.catalog import create_person, set_person_active
from app.services.circulation import circulation_report
from app.services.exports import circulation_as_csv, circulation_as_json
from app.services.generator_integration import (
    GeneratorIntegrationError,
    generator_readiness,
    latest_completed_run,
    run_generation,
)
from app.services.territory_zones import assign_territory_zone, create_zone, update_zone
from app.services.users import create_user, set_user_active, set_user_roles
from app.timeutils import format_local, local_input_now, parse_local_datetime

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")
templates.env.filters["local_datetime"] = format_local
settings = get_settings()


def _render(
    request: Request,
    template: str,
    context: dict,
    user: User | None = None,
    status_code: int = 200,
):
    return templates.TemplateResponse(
        request=request,
        name=template,
        context={"user": user, "csrf_token": ensure_csrf_token(request), **context},
        status_code=status_code,
    )


def _require_user(user: User | None) -> User:
    if not user:
        raise HTTPException(status_code=401)
    return user


def _require_map_role(user: User) -> None:
    if not user.has_role("admin", "territory_department"):
        raise HTTPException(status_code=403)


def _require_admin(user: User) -> None:
    if not user.has_role("admin"):
        raise HTTPException(status_code=403)


def _safe_data_file(value: str | None) -> Path:
    if not value:
        raise HTTPException(status_code=404)
    path = Path(value).expanduser().resolve()
    root = settings.data_root.expanduser().resolve()
    try:
        path.relative_to(root)
    except ValueError as exc:
        raise HTTPException(status_code=403) from exc
    if not path.is_file():
        raise HTTPException(status_code=404)
    return path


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
    csrf_token: str = Form(),
    db: Session = Depends(get_db),
):
    validate_csrf_token(request, csrf_token)
    normalized = username.strip().casefold()
    client_host = request.client.host if request.client else "unknown"
    guard_key = f"{client_host}:{normalized}"
    if login_guard.is_blocked(guard_key):
        return _render(
            request,
            "login.html",
            {"error": "Troppi tentativi. Attendere 15 minuti prima di riprovare."},
            status_code=429,
        )
    user = db.scalar(select(User).where(func.lower(User.username) == normalized, User.is_active.is_(True)))
    if not user or not verify_password(user.password_hash, password):
        login_guard.record_failure(guard_key)
        return _render(request, "login.html", {"error": "Credenziali non valide"}, status_code=401)
    login_guard.record_success(guard_key)
    request.session.clear()
    request.session["user_id"] = user.id
    ensure_csrf_token(request)
    user.last_login_at = datetime.now(timezone.utc)
    db.commit()
    return RedirectResponse("/dashboard", status_code=303)


@router.post("/logout")
def logout(request: Request, csrf_token: str = Form()):
    validate_csrf_token(request, csrf_token)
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
    campaigns = db.scalars(select(Campaign).where(Campaign.is_active.is_(True)).order_by(Campaign.name)).all()
    tags = db.scalars(select(Tag).order_by(Tag.name)).all()
    territories = db.scalars(
        select(Territory)
        .options(selectinload(Territory.copies), selectinload(Territory.zone))
        .where(Territory.is_active.is_(True))
        .order_by(Territory.number)
    ).all()
    active = db.scalars(
        select(Assignment)
        .options(
            selectinload(Assignment.territory).selectinload(Territory.zone),
            selectinload(Assignment.person),
            selectinload(Assignment.campaign),
            selectinload(Assignment.tags),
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

    now = datetime.now(timezone.utc)
    overdue_limit = now - relativedelta(months=settings.overdue_months)
    assignment_rows = []
    for assignment in active:
        checked_out = assignment.checked_out_at
        if checked_out.tzinfo is None:
            checked_out = checked_out.replace(tzinfo=timezone.utc)
        assignment_rows.append(
            {
                "assignment": assignment,
                "days_out": max(0, (now - checked_out).days),
                "overdue": checked_out <= overdue_limit,
            }
        )
    notification_count = db.scalar(
        select(func.count())
        .select_from(Notification)
        .where(Notification.user_id == user.id, Notification.resolved_at.is_(None))
    ) or 0
    return _render(
        request,
        "dashboard.html",
        {
            "people": people,
            "campaigns": campaigns,
            "tags": tags,
            "territory_cards": territory_cards,
            "assignment_rows": assignment_rows,
            "error": error,
            "now_local": local_input_now(),
            "can_view_maps": user.has_role("admin", "territory_department"),
            "notification_count": notification_count,
        },
        user,
    )


@router.post("/assignments/checkout")
def checkout_form(
    request: Request,
    territory_id: str = Form(),
    person_id: str = Form(),
    support: str = Form(),
    checked_out_at: str = Form(),
    notes: str = Form(default=""),
    campaign_id: str = Form(default=""),
    tag_ids: list[str] = Form(default=[]),
    csrf_token: str = Form(),
    user: User | None = Depends(current_web_user),
    db: Session = Depends(get_db),
):
    validate_csrf_token(request, csrf_token)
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
            checked_out_at=parse_local_datetime(checked_out_at),
            actor_user_id=user.id,
            notes=notes or None,
            campaign_id=campaign_id or None,
            tag_ids=tag_ids,
        )
    except (ValueError, AssignmentConflict) as exc:
        return RedirectResponse(f"/dashboard?error={quote(str(exc))}", status_code=303)
    return RedirectResponse("/dashboard", status_code=303)


@router.post("/assignments/{assignment_id}/return")
def return_form(
    assignment_id: str,
    request: Request,
    returned_at: str = Form(),
    csrf_token: str = Form(),
    user: User | None = Depends(current_web_user),
    db: Session = Depends(get_db),
):
    validate_csrf_token(request, csrf_token)
    user = _require_user(user)
    if not user.has_role("admin", "operator", "territory_department"):
        raise HTTPException(status_code=403)
    try:
        return_assignment(
            db,
            assignment_id=assignment_id,
            returned_at=parse_local_datetime(returned_at),
            actor_user_id=user.id,
        )
    except ValueError as exc:
        return RedirectResponse(f"/dashboard?error={quote(str(exc))}", status_code=303)
    return RedirectResponse("/dashboard", status_code=303)


@router.get("/availability", response_class=HTMLResponse)
def availability_page(
    request: Request,
    user: User | None = Depends(current_web_user),
    db: Session = Depends(get_db),
):
    user = _require_user(user)
    return _render(request, "availability.html", {"report": availability_report(db)}, user)


@router.get("/circulation", response_class=HTMLResponse)
def circulation_page(
    request: Request,
    user: User | None = Depends(current_web_user),
    db: Session = Depends(get_db),
):
    user = _require_user(user)
    return _render(request, "circulation.html", {"report": circulation_report(db)}, user)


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
    request: Request,
    display_name: str = Form(),
    notes: str = Form(default=""),
    csrf_token: str = Form(),
    user: User | None = Depends(current_web_user),
    db: Session = Depends(get_db),
):
    validate_csrf_token(request, csrf_token)
    user = _require_user(user)
    _require_admin(user)
    try:
        create_person(db, display_name, notes or None, user.id)
    except ValueError as exc:
        return RedirectResponse(f"/people?error={quote(str(exc))}", status_code=303)
    return RedirectResponse("/people", status_code=303)


@router.post("/people/{person_id}/status")
def people_status(
    person_id: str,
    request: Request,
    active: bool = Form(),
    csrf_token: str = Form(),
    user: User | None = Depends(current_web_user),
    db: Session = Depends(get_db),
):
    validate_csrf_token(request, csrf_token)
    user = _require_user(user)
    _require_admin(user)
    try:
        set_person_active(db, person_id=person_id, active=active, actor_user_id=user.id)
    except ValueError as exc:
        return RedirectResponse(f"/people?error={quote(str(exc))}", status_code=303)
    return RedirectResponse("/people", status_code=303)


@router.get("/campaigns", response_class=HTMLResponse)
def campaigns_page(
    request: Request,
    error: str | None = None,
    user: User | None = Depends(current_web_user),
    db: Session = Depends(get_db),
):
    user = _require_user(user)
    campaigns = db.scalars(select(Campaign).order_by(Campaign.name)).all()
    tags = db.scalars(select(Tag).order_by(Tag.name)).all()
    return _render(request, "campaigns.html", {"campaigns": campaigns, "tags": tags, "error": error}, user)


@router.post("/campaigns")
def campaigns_add(
    request: Request,
    name: str = Form(),
    description: str = Form(default=""),
    starts_at: str = Form(default=""),
    ends_at: str = Form(default=""),
    csrf_token: str = Form(),
    user: User | None = Depends(current_web_user),
    db: Session = Depends(get_db),
):
    validate_csrf_token(request, csrf_token)
    user = _require_user(user)
    _require_admin(user)
    try:
        create_campaign(
            db,
            name=name,
            description=description or None,
            starts_at=parse_local_datetime(starts_at) if starts_at else None,
            ends_at=parse_local_datetime(ends_at) if ends_at else None,
            actor_user_id=user.id,
        )
    except ValueError as exc:
        return RedirectResponse(f"/campaigns?error={quote(str(exc))}", status_code=303)
    return RedirectResponse("/campaigns", status_code=303)


@router.post("/campaigns/{campaign_id}/status")
def campaigns_status(
    campaign_id: str,
    request: Request,
    active: bool = Form(),
    csrf_token: str = Form(),
    user: User | None = Depends(current_web_user),
    db: Session = Depends(get_db),
):
    validate_csrf_token(request, csrf_token)
    user = _require_user(user)
    _require_admin(user)
    try:
        set_campaign_active(db, campaign_id=campaign_id, active=active, actor_user_id=user.id)
    except ValueError as exc:
        return RedirectResponse(f"/campaigns?error={quote(str(exc))}", status_code=303)
    return RedirectResponse("/campaigns", status_code=303)


@router.post("/tags")
def tags_add(
    request: Request,
    name: str = Form(),
    csrf_token: str = Form(),
    user: User | None = Depends(current_web_user),
    db: Session = Depends(get_db),
):
    validate_csrf_token(request, csrf_token)
    user = _require_user(user)
    _require_admin(user)
    try:
        create_tag(db, name=name, actor_user_id=user.id)
    except ValueError as exc:
        return RedirectResponse(f"/campaigns?error={quote(str(exc))}", status_code=303)
    return RedirectResponse("/campaigns", status_code=303)


@router.get("/admin/territory-zones", response_class=HTMLResponse)
def territory_zones_page(
    request: Request,
    error: str | None = None,
    message: str | None = None,
    user: User | None = Depends(current_web_user),
    db: Session = Depends(get_db),
):
    user = _require_user(user)
    _require_admin(user)
    zones = db.scalars(select(TerritoryZone).order_by(TerritoryZone.name)).all()
    territories = db.scalars(
        select(Territory)
        .options(selectinload(Territory.zone))
        .order_by(Territory.number)
    ).all()
    active_zones = [zone for zone in zones if zone.is_active]
    return _render(
        request,
        "territory_zones.html",
        {
            "zones": zones,
            "active_zones": active_zones,
            "territories": territories,
            "error": error,
            "message": message,
        },
        user,
    )


@router.post("/admin/territory-zones")
def territory_zones_add(
    request: Request,
    name: str = Form(),
    csrf_token: str = Form(),
    user: User | None = Depends(current_web_user),
    db: Session = Depends(get_db),
):
    validate_csrf_token(request, csrf_token)
    user = _require_user(user)
    _require_admin(user)
    try:
        create_zone(db, name=name, actor_user_id=user.id)
    except ValueError as exc:
        return RedirectResponse(f"/admin/territory-zones?error={quote(str(exc))}", status_code=303)
    return RedirectResponse(
        f"/admin/territory-zones?message={quote('Zona creata')}", status_code=303
    )


@router.post("/admin/territory-zones/{zone_id}")
def territory_zones_update(
    zone_id: str,
    request: Request,
    name: str = Form(default=""),
    active: bool | None = Form(default=None),
    csrf_token: str = Form(),
    user: User | None = Depends(current_web_user),
    db: Session = Depends(get_db),
):
    validate_csrf_token(request, csrf_token)
    user = _require_user(user)
    _require_admin(user)
    try:
        update_zone(
            db,
            zone_id=zone_id,
            name=name or None,
            active=active,
            actor_user_id=user.id,
        )
    except ValueError as exc:
        return RedirectResponse(f"/admin/territory-zones?error={quote(str(exc))}", status_code=303)
    return RedirectResponse(
        f"/admin/territory-zones?message={quote('Zona aggiornata')}", status_code=303
    )


@router.post("/admin/territories/{territory_id}/zone")
def territory_zone_assign_form(
    territory_id: str,
    request: Request,
    zone_id: str = Form(),
    csrf_token: str = Form(),
    user: User | None = Depends(current_web_user),
    db: Session = Depends(get_db),
):
    validate_csrf_token(request, csrf_token)
    user = _require_user(user)
    _require_admin(user)
    try:
        assign_territory_zone(
            db,
            territory_id=territory_id,
            zone_id=zone_id,
            actor_user_id=user.id,
        )
    except ValueError as exc:
        return RedirectResponse(f"/admin/territory-zones?error={quote(str(exc))}", status_code=303)
    return RedirectResponse(
        f"/admin/territory-zones?message={quote('Territorio aggiornato')}", status_code=303
    )


@router.get("/notifications", response_class=HTMLResponse)
def notifications_page(
    request: Request,
    user: User | None = Depends(current_web_user),
    db: Session = Depends(get_db),
):
    user = _require_user(user)
    rows = db.scalars(
        select(Notification)
        .where(Notification.user_id == user.id)
        .order_by(Notification.resolved_at.is_not(None), Notification.created_at.desc())
    ).all()
    return _render(request, "notifications.html", {"notifications": rows}, user)


@router.post("/notifications/{notification_id}/read")
def notification_read(
    notification_id: str,
    request: Request,
    csrf_token: str = Form(),
    user: User | None = Depends(current_web_user),
    db: Session = Depends(get_db),
):
    validate_csrf_token(request, csrf_token)
    user = _require_user(user)
    row = db.scalar(
        select(Notification).where(Notification.id == notification_id, Notification.user_id == user.id)
    )
    if not row:
        raise HTTPException(status_code=404)
    row.read_at = row.read_at or datetime.now(timezone.utc)
    db.commit()
    return RedirectResponse("/notifications", status_code=303)


@router.get("/admin/users", response_class=HTMLResponse)
def users_page(
    request: Request,
    error: str | None = None,
    user: User | None = Depends(current_web_user),
    db: Session = Depends(get_db),
):
    user = _require_user(user)
    _require_admin(user)
    users = db.scalars(select(User).options(selectinload(User.roles)).order_by(User.username)).all()
    roles = db.scalars(select(Role).order_by(Role.name)).all()
    return _render(request, "users.html", {"users": users, "roles": roles, "error": error}, user)


@router.post("/admin/users")
def users_add(
    request: Request,
    username: str = Form(),
    password: str = Form(),
    email: str = Form(default=""),
    role_names: list[str] = Form(default=[]),
    csrf_token: str = Form(),
    user: User | None = Depends(current_web_user),
    db: Session = Depends(get_db),
):
    validate_csrf_token(request, csrf_token)
    user = _require_user(user)
    _require_admin(user)
    try:
        create_user(
            db,
            username=username,
            password=password,
            email=email or None,
            role_names=role_names or ["viewer"],
            actor_user_id=user.id,
        )
    except ValueError as exc:
        return RedirectResponse(f"/admin/users?error={quote(str(exc))}", status_code=303)
    return RedirectResponse("/admin/users", status_code=303)


@router.post("/admin/users/{user_id}/roles")
def users_roles(
    user_id: str,
    request: Request,
    role_names: list[str] = Form(default=[]),
    csrf_token: str = Form(),
    user: User | None = Depends(current_web_user),
    db: Session = Depends(get_db),
):
    validate_csrf_token(request, csrf_token)
    user = _require_user(user)
    _require_admin(user)
    try:
        set_user_roles(db, user_id=user_id, role_names=role_names or ["viewer"], actor_user_id=user.id)
    except ValueError as exc:
        return RedirectResponse(f"/admin/users?error={quote(str(exc))}", status_code=303)
    return RedirectResponse("/admin/users", status_code=303)


@router.post("/admin/users/{user_id}/status")
def users_status(
    user_id: str,
    request: Request,
    active: bool = Form(),
    csrf_token: str = Form(),
    user: User | None = Depends(current_web_user),
    db: Session = Depends(get_db),
):
    validate_csrf_token(request, csrf_token)
    user = _require_user(user)
    _require_admin(user)
    try:
        set_user_active(db, user_id=user_id, active=active, actor_user_id=user.id)
    except ValueError as exc:
        return RedirectResponse(f"/admin/users?error={quote(str(exc))}", status_code=303)
    return RedirectResponse("/admin/users", status_code=303)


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
    request: Request,
    if_changed: bool = Form(default=False),
    force: bool = Form(default=False),
    csrf_token: str = Form(),
    user: User | None = Depends(current_web_user),
    db: Session = Depends(get_db),
):
    validate_csrf_token(request, csrf_token)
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
    path = _safe_data_file(run.global_map_path if run else None)
    return FileResponse(path, media_type="text/html; charset=utf-8")


@router.get("/territories/{territory_id}", response_class=HTMLResponse)
def territory_detail_page(
    territory_id: str,
    request: Request,
    user: User | None = Depends(current_web_user),
    db: Session = Depends(get_db),
):
    user = _require_user(user)
    territory = db.scalar(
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
    if not territory:
        raise HTTPException(status_code=404)
    document = next(
        (
            item
            for item in sorted(territory.documents, key=lambda row: row.version, reverse=True)
            if item.is_published
        ),
        None,
    )
    history = sorted(territory.assignments, key=lambda row: row.checked_out_at, reverse=True)
    return _render(
        request,
        "territory_detail.html",
        {
            "territory": territory,
            "document": document,
            "history_recent": history[:3],
            "history_older": history[3:],
            "history_count": len(history),
            "can_view_maps": user.has_role("admin", "territory_department"),
        },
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
    path = _safe_data_file(document.map_path if document else None)
    return FileResponse(path, media_type="text/html; charset=utf-8")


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
    if not territory:
        raise HTTPException(status_code=404)
    path = _safe_data_file(document.table_path if document else None)
    return FileResponse(
        path,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=f"territorio_{territory.number:03d}.xlsx",
    )
