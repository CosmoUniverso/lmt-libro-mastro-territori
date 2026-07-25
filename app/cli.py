import json
from datetime import datetime, timezone
from getpass import getpass
from pathlib import Path

import typer
from sqlalchemy import select

from app.bootstrap import seed_roles
from app.config import get_settings
from app.db import SessionLocal, create_schema
from app.models import GenerationMode, GenerationRun, Person, Role, Territory, User
from app.security import generate_api_token, hash_password
from app.services.assignments import checkout, return_assignment
from app.services.catalog import create_person, create_territory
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

app = typer.Typer(help="CLI locale di LMT - Libro Mastro Territori")
territory_app = typer.Typer(help="Gestione territori")
person_app = typer.Typer(help="Gestione persone")
assignment_app = typer.Typer(help="Gestione uscite e rientri")
circulation_app = typer.Typer(help="Statistiche di percorrenza")
notification_app = typer.Typer(help="Notifiche")
generator_app = typer.Typer(help="Integrazione con Generatore di Territori")
app.add_typer(territory_app, name="territory")
app.add_typer(person_app, name="person")
app.add_typer(assignment_app, name="assignment")
app.add_typer(circulation_app, name="circulation")
app.add_typer(notification_app, name="notifications")
app.add_typer(generator_app, name="generator")


@app.command("init-db")
def init_db() -> None:
    create_schema()
    with SessionLocal() as db:
        seed_roles(db)
    typer.echo("Schema inizializzato")


@app.command("create-admin")
def create_admin(username: str = typer.Option(...), password: str | None = typer.Option(None)) -> None:
    create_schema()
    if password is None:
        password = getpass("Password: ")
    with SessionLocal() as db:
        seed_roles(db)
        if db.scalar(select(User).where(User.username == username)):
            raise typer.BadParameter("Username già presente")
        role = db.scalar(select(Role).where(Role.name == "admin"))
        user = User(username=username, password_hash=hash_password(password), roles=[role])
        db.add(user)
        db.commit()
        typer.echo(f"Admin creato: {username}")


@app.command("create-token")
def create_token(username: str, name: str = "cli") -> None:
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == username))
        if not user:
            raise typer.BadParameter("Utente non trovato")
        raw = generate_api_token(db, user, name)
        typer.echo(raw)
        typer.echo("Salvare ora il token: non verrà mostrato nuovamente.", err=True)


@territory_app.command("add")
def territory_add(number: int, title: str | None = None) -> None:
    with SessionLocal() as db:
        row = create_territory(db, number, title, None)
        typer.echo(f"Territorio creato: {row.number} ({row.id})")


@territory_app.command("list")
def territory_list() -> None:
    with SessionLocal() as db:
        rows = db.scalars(select(Territory).order_by(Territory.number)).all()
        for row in rows:
            typer.echo(
                f"{row.number}\t{row.id}\t{row.title or ''}\t"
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


@assignment_app.command("checkout")
def assignment_checkout(
    territory: int,
    person: str,
    copy: str = typer.Option("both", help="physical, digital, both"),
    at: str | None = None,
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


@notification_app.command("check-overdue")
def notification_check() -> None:
    with SessionLocal() as db:
        created = check_overdue(db)
    typer.echo(f"Notifiche create: {created}")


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
    create_schema()
    with SessionLocal() as db:
        db.execute(select(1))
        territories = len(db.scalars(select(Territory)).all())
        people = len(db.scalars(select(Person)).all())
        latest = latest_completed_run(db)
    typer.echo(
        json.dumps(
            {
                "database": "ok",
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
