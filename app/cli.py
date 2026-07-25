import json
from datetime import datetime, timezone
from getpass import getpass
from pathlib import Path

import typer
from sqlalchemy import select, text
from sqlalchemy.orm import selectinload

from app import __version__
from app.bootstrap import seed_defaults
from app.config import get_settings, validate_runtime_settings
from app.db import SessionLocal, create_schema
from app.models import Campaign, GenerationMode, GenerationRun, Notification, Person, Role, Tag, Territory, TerritoryZone, User
from app.security import generate_api_token
from app.services.assignments import checkout, return_assignment
from app.services.availability import availability_report
from app.services.campaigns import create_campaign, create_tag, set_campaign_active
from app.services.catalog import create_person, create_territory, set_person_active
from app.services.circulation import circulation_report
from app.services.exports import circulation_as_csv, circulation_as_json
from app.services.generator_integration import (
    GeneratorIntegrationError,
    generator_readiness,
    import_existing_output,
    latest_completed_run,
    run_generation,
    source_fingerprint,
)
from app.services.notifications import check_overdue
from app.services.territory_zones import assign_territory_zone, create_zone, update_zone
from app.services.users import create_user, reset_user_password, set_user_active, set_user_roles

app = typer.Typer(help="CLI locale di LMT - Libro Mastro Territori", no_args_is_help=True)
territory_app = typer.Typer(help="Gestione territori")
person_app = typer.Typer(help="Gestione persone")
assignment_app = typer.Typer(help="Gestione uscite e rientri")
circulation_app = typer.Typer(help="Statistiche di percorrenza")
notification_app = typer.Typer(help="Notifiche")
generator_app = typer.Typer(help="Integrazione con Generatore di Territori")
user_app = typer.Typer(help="Utenti e permessi")
campaign_app = typer.Typer(help="Campagne speciali")
tag_app = typer.Typer(help="Tag delle assegnazioni")
zone_app = typer.Typer(help="Tag zona dei territori")
app.add_typer(territory_app, name="territory")
app.add_typer(person_app, name="person")
app.add_typer(assignment_app, name="assignment")
app.add_typer(circulation_app, name="circulation")
app.add_typer(notification_app, name="notifications")
app.add_typer(generator_app, name="generator")
app.add_typer(user_app, name="user")
app.add_typer(campaign_app, name="campaign")
app.add_typer(tag_app, name="tag")
app.add_typer(zone_app, name="zone")


def _password_twice() -> str:
    first = getpass("Password: ")
    second = getpass("Ripeti password: ")
    if first != second:
        raise typer.BadParameter("Le password non coincidono")
    return first


@app.command("init-db")
def init_db() -> None:
    create_schema()
    with SessionLocal() as db:
        seed_defaults(db)
    typer.echo("Schema inizializzato")


@app.command("create-admin")
def create_admin(username: str = typer.Option(...), password: str | None = typer.Option(None)) -> None:
    create_schema()
    password = password or _password_twice()
    with SessionLocal() as db:
        seed_defaults(db)
        try:
            user = create_user(
                db,
                username=username,
                password=password,
                role_names=["admin"],
                actor_user_id=None,
            )
        except ValueError as exc:
            raise typer.BadParameter(str(exc)) from exc
    typer.echo(f"Admin creato: {user.username}")


@app.command("create-token")
def create_token(username: str, name: str = "cli") -> None:
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == username.strip().casefold()))
        if not user:
            raise typer.BadParameter("Utente non trovato")
        raw = generate_api_token(db, user, name)
        typer.echo(raw)
        typer.echo("Salvare ora il token: non verrà mostrato nuovamente.", err=True)


@app.command("version")
def version() -> None:
    typer.echo(__version__)


@territory_app.command("add")
def territory_add(number: int, title: str | None = None) -> None:
    with SessionLocal() as db:
        row = create_territory(db, number, title, None)
        typer.echo(f"Territorio creato: {row.number} ({row.id})")


@territory_app.command("list")
def territory_list() -> None:
    with SessionLocal() as db:
        rows = db.scalars(
            select(Territory).options(selectinload(Territory.zone)).order_by(Territory.number)
        ).all()
        for row in rows:
            typer.echo(
                f"{row.number}\t{row.id}\t{row.title or ''}\t{row.zone.name}\t"
                f"famiglie={row.family_count or ''}\tindirizzi={row.address_count or ''}"
            )


@person_app.command("add")
def person_add(name: str) -> None:
    with SessionLocal() as db:
        row = create_person(db, name, None, None)
        typer.echo(f"Persona creata: {row.display_name} ({row.id})")


@person_app.command("list")
def person_list() -> None:
    with SessionLocal() as db:
        for row in db.scalars(select(Person).order_by(Person.display_name)):
            typer.echo(f"{row.display_name}\t{row.id}\t{'attivo' if row.is_active else 'disattivato'}")


@person_app.command("set-active")
def person_set_active(person_id: str, active: bool = typer.Option(..., "--active/--inactive")) -> None:
    with SessionLocal() as db:
        try:
            row = set_person_active(db, person_id=person_id, active=active, actor_user_id=None)
        except ValueError as exc:
            raise typer.BadParameter(str(exc)) from exc
    typer.echo(f"{row.display_name}: {'attivo' if row.is_active else 'disattivato'}")


@assignment_app.command("checkout")
def assignment_checkout(
    territory: int,
    person: str,
    copy: str = typer.Option("both", help="physical, digital, both"),
    at: str | None = None,
    campaign: str | None = None,
    tags: list[str] = typer.Option(None, "--tag"),
) -> None:
    with SessionLocal() as db:
        territory_row = db.scalar(select(Territory).where(Territory.number == territory))
        person_row = db.scalar(select(Person).where(Person.id == person))
        if not territory_row or not person_row:
            raise typer.BadParameter("Territorio o persona non trovato")
        kinds = [copy] if copy != "both" else ["physical", "digital"]
        when = datetime.fromisoformat(at) if at else datetime.now(timezone.utc)
        row = checkout(
            db,
            territory_id=territory_row.id,
            person_id=person_row.id,
            copy_kinds=kinds,
            checked_out_at=when,
            actor_user_id=None,
            campaign_id=campaign,
            tag_ids=tags or [],
        )
        typer.echo(row.id)


@assignment_app.command("return")
def assignment_return(assignment_id: str, at: str | None = None) -> None:
    with SessionLocal() as db:
        when = datetime.fromisoformat(at) if at else datetime.now(timezone.utc)
        row = return_assignment(
            db,
            assignment_id=assignment_id,
            returned_at=when,
            actor_user_id=None,
        )
        typer.echo(f"Rientro registrato; completata={row.completed_at is not None}")


@circulation_app.command("report")
def circulation_report_command(
    format: str = typer.Option("table", help="table, json, csv"),
    output: Path | None = None,
) -> None:
    with SessionLocal() as db:
        report = circulation_report(db)
    if format == "json":
        content = circulation_as_json(report)
    elif format == "csv":
        content = circulation_as_csv(report)
    elif format == "table":
        lines = ["Territorio\t6 mesi\t12 mesi"]
        lines.extend(
            f"{row['territory_number']}\t{row['returns_6m']}\t{row['returns_12m']}"
            for row in report["territories"]
        )
        lines.append(f"TOTALE\t{report['totals']['returns_6m']}\t{report['totals']['returns_12m']}")
        content = "\n".join(lines)
    else:
        raise typer.BadParameter("Formato non valido")
    if output:
        output.write_text(content, encoding="utf-8")
        typer.echo(str(output))
    else:
        typer.echo(content)


@territory_app.command("availability")
def territory_availability(format: str = typer.Option("table", help="table, json")) -> None:
    with SessionLocal() as db:
        report = availability_report(db)
    if format == "json":
        typer.echo(json.dumps(report, ensure_ascii=False, indent=2, default=str))
        return
    typer.echo("Territorio\tUltimo rientro\tGiorni\tFisico\tDigitale")
    for row in report["returned_oldest_first"]:
        typer.echo(
            f"{row['territory_number']}\t{row['last_return_at']}\t{row['days_since_return']}\t"
            f"{row['physical_available']}\t{row['digital_available']}"
        )


@notification_app.command("check-overdue")
def notification_check() -> None:
    with SessionLocal() as db:
        created = check_overdue(db)
    typer.echo(f"Notifiche create: {created}")


@notification_app.command("list")
def notification_list(username: str | None = None, include_resolved: bool = False) -> None:
    with SessionLocal() as db:
        statement = select(Notification).order_by(Notification.created_at.desc())
        if username:
            user = db.scalar(select(User).where(User.username == username.strip().casefold()))
            if not user:
                raise typer.BadParameter("Utente non trovato")
            statement = statement.where(Notification.user_id == user.id)
        if not include_resolved:
            statement = statement.where(Notification.resolved_at.is_(None))
        rows = db.scalars(statement).all()
    for row in rows:
        typer.echo(f"{row.created_at}\t{row.user_id}\t{row.message}\t{row.id}")


@user_app.command("list")
def user_list() -> None:
    with SessionLocal() as db:
        rows = db.scalars(select(User).options(selectinload(User.roles)).order_by(User.username)).all()
    for row in rows:
        typer.echo(
            f"{row.username}\t{row.id}\t{'active' if row.is_active else 'disabled'}\t"
            + ",".join(sorted(role.name for role in row.roles))
        )


@user_app.command("add")
def user_add(
    username: str,
    role: list[str] = typer.Option(["viewer"], "--role"),
    email: str | None = None,
    password: str | None = typer.Option(None),
) -> None:
    password = password or _password_twice()
    with SessionLocal() as db:
        seed_defaults(db)
        try:
            row = create_user(
                db,
                username=username,
                password=password,
                role_names=role,
                email=email,
                actor_user_id=None,
            )
        except ValueError as exc:
            raise typer.BadParameter(str(exc)) from exc
    typer.echo(f"Utente creato: {row.username} ({row.id})")


@user_app.command("set-roles")
def user_set_roles(username: str, role: list[str] = typer.Option(..., "--role")) -> None:
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == username.strip().casefold()))
        if not user:
            raise typer.BadParameter("Utente non trovato")
        try:
            row = set_user_roles(db, user_id=user.id, role_names=role, actor_user_id=None)
        except ValueError as exc:
            raise typer.BadParameter(str(exc)) from exc
    typer.echo(f"Ruoli: {', '.join(sorted(item.name for item in row.roles))}")


@user_app.command("set-active")
def user_set_active(username: str, active: bool = typer.Option(..., "--active/--inactive")) -> None:
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == username.strip().casefold()))
        if not user:
            raise typer.BadParameter("Utente non trovato")
        try:
            row = set_user_active(db, user_id=user.id, active=active, actor_user_id=None)
        except ValueError as exc:
            raise typer.BadParameter(str(exc)) from exc
    typer.echo(f"{row.username}: {'attivo' if row.is_active else 'disattivato'}")


@user_app.command("reset-password")
def user_reset_password(username: str, password: str | None = typer.Option(None)) -> None:
    password = password or _password_twice()
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == username.strip().casefold()))
        if not user:
            raise typer.BadParameter("Utente non trovato")
        try:
            reset_user_password(db, user_id=user.id, password=password, actor_user_id=None)
        except ValueError as exc:
            raise typer.BadParameter(str(exc)) from exc
    typer.echo("Password aggiornata")


@campaign_app.command("list")
def campaign_list() -> None:
    with SessionLocal() as db:
        rows = db.scalars(select(Campaign).order_by(Campaign.name)).all()
    for row in rows:
        typer.echo(f"{row.name}\t{row.id}\t{'active' if row.is_active else 'archived'}")


@campaign_app.command("add")
def campaign_add(name: str, description: str | None = None) -> None:
    with SessionLocal() as db:
        row = create_campaign(
            db,
            name=name,
            description=description,
            starts_at=None,
            ends_at=None,
            actor_user_id=None,
        )
    typer.echo(f"Campagna creata: {row.name} ({row.id})")


@campaign_app.command("set-active")
def campaign_set_active(campaign_id: str, active: bool = typer.Option(..., "--active/--inactive")) -> None:
    with SessionLocal() as db:
        row = set_campaign_active(db, campaign_id=campaign_id, active=active, actor_user_id=None)
    typer.echo(f"{row.name}: {'attiva' if row.is_active else 'archiviata'}")


@tag_app.command("list")
def tag_list() -> None:
    with SessionLocal() as db:
        for row in db.scalars(select(Tag).order_by(Tag.name)):
            typer.echo(f"{row.name}\t{row.id}")


@tag_app.command("add")
def tag_add(name: str) -> None:
    with SessionLocal() as db:
        row = create_tag(db, name=name, actor_user_id=None)
    typer.echo(f"Tag creato: {row.name} ({row.id})")


@zone_app.command("list")
def zone_list(include_archived: bool = typer.Option(False, "--all")) -> None:
    with SessionLocal() as db:
        statement = select(TerritoryZone).order_by(TerritoryZone.name)
        if not include_archived:
            statement = statement.where(TerritoryZone.is_active.is_(True))
        rows = db.scalars(statement).all()
    for row in rows:
        typer.echo(f"{row.name}\t{row.id}\t{'active' if row.is_active else 'archived'}")


@zone_app.command("add")
def zone_add(name: str) -> None:
    with SessionLocal() as db:
        try:
            row = create_zone(db, name=name, actor_user_id=None)
        except ValueError as exc:
            raise typer.BadParameter(str(exc)) from exc
    typer.echo(f"Zona creata: {row.name} ({row.id})")


@zone_app.command("rename")
def zone_rename(zone_id: str, name: str) -> None:
    with SessionLocal() as db:
        try:
            row = update_zone(
                db, zone_id=zone_id, name=name, active=None, actor_user_id=None
            )
        except ValueError as exc:
            raise typer.BadParameter(str(exc)) from exc
    typer.echo(f"Zona rinominata: {row.name}")


@zone_app.command("set-active")
def zone_set_active(
    zone_id: str, active: bool = typer.Option(..., "--active/--inactive")
) -> None:
    with SessionLocal() as db:
        try:
            row = update_zone(
                db, zone_id=zone_id, name=None, active=active, actor_user_id=None
            )
        except ValueError as exc:
            raise typer.BadParameter(str(exc)) from exc
    typer.echo(f"{row.name}: {'attiva' if row.is_active else 'archiviata'}")


@zone_app.command("assign")
def zone_assign(territory: int, zone_id: str) -> None:
    with SessionLocal() as db:
        territory_row = db.scalar(select(Territory).where(Territory.number == territory))
        if not territory_row:
            raise typer.BadParameter("Territorio non trovato")
        try:
            row = assign_territory_zone(
                db,
                territory_id=territory_row.id,
                zone_id=zone_id,
                actor_user_id=None,
            )
        except ValueError as exc:
            raise typer.BadParameter(str(exc)) from exc
    typer.echo(f"Territorio {row.number}: {row.zone.name}")


def _print_run(run: GenerationRun, changed: bool | None = None) -> None:
    payload = {
        "id": run.id,
        "status": run.status.value,
        "mode": run.mode.value,
        "generator_version": run.generator_version,
        "source_path": run.source_path,
        "source_fingerprint": run.source_fingerprint,
        "started_at": run.started_at.isoformat(),
        "completed_at": run.completed_at.isoformat() if run.completed_at else None,
        "report": run.report,
        "error_message": run.error_message,
    }
    if changed is not None:
        payload["changed"] = changed
    typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))


@generator_app.command("status")
def generator_status(show_fingerprint: bool = typer.Option(False, "--fingerprint")) -> None:
    settings = get_settings()
    readiness = generator_readiness(settings)
    with SessionLocal() as db:
        latest = latest_completed_run(db)
    payload: dict = {"configuration": readiness, "latest_completed_run": None}
    if latest:
        payload["latest_completed_run"] = {
            "id": latest.id,
            "completed_at": latest.completed_at.isoformat() if latest.completed_at else None,
            "report": latest.report,
            "source_fingerprint": latest.source_fingerprint,
        }
    if show_fingerprint and readiness.get("ready"):
        payload["current_source_fingerprint"] = source_fingerprint(settings)
    typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))


@generator_app.command("sync")
def generator_sync(
    if_changed: bool = typer.Option(True, "--if-changed/--always"),
    force: bool = typer.Option(False, "--force"),
) -> None:
    with SessionLocal() as db:
        try:
            run, changed = run_generation(
                db,
                actor_user_id=None,
                mode=GenerationMode.bootstrap_reset,
                if_changed=if_changed,
                force=force,
            )
        except GeneratorIntegrationError as exc:
            typer.echo(json.dumps({"error": {"code": exc.code, "message": str(exc)}}, ensure_ascii=False), err=True)
            raise typer.Exit(code=2) from exc
    _print_run(run, changed)


@generator_app.command("import-output")
def generator_import_output(workbook: Path) -> None:
    with SessionLocal() as db:
        try:
            run = import_existing_output(db, workbook_path=workbook, actor_user_id=None)
        except GeneratorIntegrationError as exc:
            typer.echo(json.dumps({"error": {"code": exc.code, "message": str(exc)}}, ensure_ascii=False), err=True)
            raise typer.Exit(code=2) from exc
    _print_run(run, True)


@generator_app.command("runs")
def generator_runs(limit: int = typer.Option(20, min=1, max=100)) -> None:
    with SessionLocal() as db:
        rows = db.scalars(select(GenerationRun).order_by(GenerationRun.started_at.desc()).limit(limit)).all()
    typer.echo(
        json.dumps(
            [
                {
                    "id": row.id,
                    "status": row.status.value,
                    "mode": row.mode.value,
                    "started_at": row.started_at.isoformat(),
                    "completed_at": row.completed_at.isoformat() if row.completed_at else None,
                    "report": row.report,
                    "error_message": row.error_message,
                }
                for row in rows
            ],
            ensure_ascii=False,
            indent=2,
        )
    )


@app.command("doctor")
def doctor() -> None:
    settings = get_settings()
    validate_runtime_settings(settings)
    with SessionLocal() as db:
        db.execute(text("SELECT 1"))
        territories = len(db.scalars(select(Territory)).all())
        people = len(db.scalars(select(Person)).all())
        latest = latest_completed_run(db)
        try:
            revision = db.scalar(text("SELECT version_num FROM alembic_version"))
        except Exception:
            revision = None
    writable_probe = settings.data_root / ".doctor-write-test"
    writable_probe.write_text("ok", encoding="utf-8")
    writable_probe.unlink()
    typer.echo(
        json.dumps(
            {
                "status": "ok",
                "version": __version__,
                "environment": settings.environment,
                "database": "ok",
                "database_revision": revision,
                "data_root": str(settings.data_root.resolve()),
                "data_root_writable": True,
                "territories": territories,
                "people": people,
                "generator": generator_readiness(),
                "latest_generation_run_id": latest.id if latest else None,
            },
            indent=2,
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    app()
