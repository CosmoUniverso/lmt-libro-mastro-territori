import json
import warnings
from datetime import datetime, timezone
from getpass import GetPassWarning, getpass
from pathlib import Path

import typer
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import selectinload

from app import __version__
from app.bootstrap import seed_defaults
from app.config import get_settings
from app.control_db import ControlSessionLocal, create_control_schema
from app.control_models import Congregation, GlobalUser
from app.db import SessionLocal, create_schema
from app.models import (
    Campaign,
    CatalogImportMode,
    CatalogRevision,
    GenerationMode,
    GenerationRun,
    Notification,
    Person,
    Role,
    Tag,
    Territory,
    TerritoryBook,
    TerritoryShareLink,
    TerritoryZone,
    User,
)
from app.security import generate_api_token
from app.services.global_auth import create_general_admin, generate_global_api_token, normalize_global_username
from app.services.assignments import checkout, return_assignment
from app.services.availability import availability_report
from app.services.campaigns import create_campaign, create_tag, set_campaign_active
from app.services.catalog import create_person, create_territory, set_person_active
from app.services.catalog_imports import (
    CatalogImportError,
    create_revision,
    create_share_link,
    publish_revision,
    revoke_share_link,
    rollback_revision,
    store_upload,
    validate_revision,
)
from app.services.circulation import circulation_report
from app.services.exports import circulation_as_csv, circulation_as_json, circulation_as_pdf
from app.services.generator_integration import (
    GeneratorIntegrationError,
    configured_paths,
    generator_readiness,
    import_existing_output,
    latest_completed_run,
    run_generation,
    source_fingerprint,
)
from app.services.notifications import check_overdue
from app.services.search import global_search
from app.services.search_exports import search_as_csv, search_payload, search_rows
from app.services.territory_zones import assign_territory_zone, create_zone, update_zone
from app.services.tenant_configuration import effective_map_links, effective_overdue_months, update_tenant_configuration
from app.services.users import create_user, reset_user_password, set_user_active, set_user_roles
from app.services.congregations import (
    adopt_existing_database, congregation_health, list_congregations, provision_congregation,
    reset_congregation_admin_password, set_congregation_status, upgrade_all_congregations,
)
from app.tenant_context import set_tenant_context
from app.tenancy import tenant_data_root_for_session, tenant_registry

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
maps_app = typer.Typer(help="Collegamenti e mappe territoriali")
catalog_app = typer.Typer(help="Importazione e revisioni dei cataloghi")
share_app = typer.Typer(help="Link temporanei di condivisione")
congregation_app = typer.Typer(help="Gestione multi-congregazione")
v2_app = typer.Typer(help="Migrazione controllata dei registri dello storico V2")
app.add_typer(territory_app, name="territory")
app.add_typer(person_app, name="person")
app.add_typer(assignment_app, name="assignment")
app.add_typer(circulation_app, name="circulation")
app.add_typer(notification_app, name="notifications")
# Generatore separato: comandi non registrati nella CLI LMT.
app.add_typer(user_app, name="user")
app.add_typer(campaign_app, name="campaign")
app.add_typer(tag_app, name="tag")
app.add_typer(zone_app, name="zone")
app.add_typer(maps_app, name="maps")
app.add_typer(catalog_app, name="catalog")
app.add_typer(share_app, name="share")
app.add_typer(congregation_app, name="congregation")
app.add_typer(v2_app, name="v2")


@app.callback()
def cli_context(
    ctx: typer.Context,
    congregation: str | None = typer.Option(None, "--congregation", help="Codice congregazione per i comandi locali"),
) -> None:
    settings = get_settings()
    if ctx.invoked_subcommand == "doctor":
        ctx.obj = congregation
        return
    if not settings.multi_tenant_enabled:
        return
    if congregation:
        row = tenant_registry.get_congregation_by_slug(congregation.strip().casefold())
        if not row:
            raise typer.BadParameter("Congregazione non trovata")
        _row, factory = tenant_registry.session_factory(row.id)
        globals()["SessionLocal"] = factory
        set_tenant_context(row.id, row.slug)
        return
    allowed_without_tenant = {"version", "create-general-admin", "create-global-token", "congregation", "init-control-db"}
    if ctx.invoked_subcommand not in allowed_without_tenant:
        raise typer.BadParameter("Specificare --congregation CODICE per questo comando")


def _password_twice() -> str:
    first = getpass("Password: ")
    second = getpass("Ripeti password: ")
    if first != second:
        raise typer.BadParameter("Le password non coincidono")
    return first


@app.command("init-db")
def init_db() -> None:
    if get_settings().multi_tenant_enabled:
        raise typer.BadParameter("Usare init-control-db e congregation provision/adopt")
    create_schema()
    with SessionLocal() as db:
        seed_defaults(db)
    typer.echo("Schema inizializzato")


@app.command("create-admin")
def create_admin(username: str = typer.Option(...), password: str | None = typer.Option(None)) -> None:
    if get_settings().multi_tenant_enabled:
        raise typer.BadParameter("L’amministratore locale viene creato con congregation provision")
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


@app.command("init-control-db")
def init_control_db() -> None:
    create_control_schema()
    typer.echo("Database centrale inizializzato")


@app.command("create-general-admin")
def create_general_admin_command(
    username: str = typer.Option(...),
    password: str | None = typer.Option(None),
    email: str | None = typer.Option(None),
    if_exists_ok: bool = typer.Option(False, "--if-exists-ok", help="Accetta un amministratore generale attivo già presente"),
) -> None:
    normalized = normalize_global_username(username)
    if not normalized or len(normalized) > 120:
        raise typer.BadParameter("Nome utente non valido")
    create_control_schema()
    with ControlSessionLocal() as control:
        existing = control.scalar(select(GlobalUser).where(func.lower(GlobalUser.username) == normalized))
        if existing:
            if if_exists_ok and existing.is_general_admin and existing.is_active:
                typer.echo("Amministratore generale già presente e attivo. Password invariata.")
                return
            raise typer.BadParameter("Nome utente già presente")
    while password is None:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", GetPassWarning)
                first = getpass("Password (almeno 12 caratteri, Invio per annullare): ")
                if not first:
                    raise EOFError
                if len(first) < 12:
                    typer.echo("La password deve contenere almeno 12 caratteri. Riprova.", err=True)
                    continue
                second = getpass("Ripeti password: ")
                if not second:
                    raise EOFError
                if first != second:
                    typer.echo("Le password non coincidono. Riprova.", err=True)
                    continue
                password = first
        except (EOFError, KeyboardInterrupt, GetPassWarning):
            typer.echo("Creazione amministratore annullata.", err=True)
            raise typer.Exit(3) from None
    with ControlSessionLocal() as control:
        try:
            row = create_general_admin(control, username=username, password=password, email=email)
        except ValueError as exc:
            raise typer.BadParameter(str(exc)) from exc
    typer.echo(f"Amministratore generale creato: {row.username}")


@app.command("create-global-token")
def create_global_token_command(username: str, name: str = "cli") -> None:
    with ControlSessionLocal() as control:
        row = control.scalar(select(GlobalUser).where(GlobalUser.username == username.strip().casefold()))
        if not row or not row.is_general_admin:
            raise typer.BadParameter("Amministratore generale non trovato")
        raw = generate_global_api_token(control, row, name)
    typer.echo(raw)
    typer.echo("Salvare ora il token: non verrà mostrato nuovamente.", err=True)


@congregation_app.command("list")
def congregation_list_command() -> None:
    with ControlSessionLocal() as control:
        rows = list_congregations(control)
    typer.echo(json.dumps([{
        "id": row.id, "name": row.name, "slug": row.slug, "status": row.status.value,
        "database": row.database_name, "database_user": row.database_user, "schema_version": row.schema_version
    } for row in rows], ensure_ascii=False, indent=2, default=str))


@congregation_app.command("provision")
def congregation_provision_command(
    name: str = typer.Option(...), slug: str = typer.Option(...),
    admin_username: str = typer.Option("admin"), admin_email: str | None = typer.Option(None),
    general_admin: str = typer.Option(..., help="Username dell’amministratore generale autore"),
) -> None:
    with ControlSessionLocal() as control:
        actor = control.scalar(select(GlobalUser).where(GlobalUser.username == general_admin.strip().casefold(), GlobalUser.is_general_admin.is_(True)))
        if not actor:
            raise typer.BadParameter("Amministratore generale non trovato")
        try:
            congregation, admin, temporary_password = provision_congregation(
                control, name=name, slug=slug, actor_user_id=actor.id,
                admin_username=admin_username, admin_email=admin_email
            )
        except Exception as exc:
            raise typer.BadParameter(str(exc)) from exc
    typer.echo(json.dumps({
        "congregation": congregation.slug, "admin": admin.username,
        "temporary_password": temporary_password, "must_change_password": True
    }, ensure_ascii=False, indent=2))
    typer.echo("La password temporanea viene mostrata una sola volta.", err=True)


@congregation_app.command("adopt-existing")
def congregation_adopt_command(
    name: str = typer.Option(...), slug: str = typer.Option(...),
    database_url: str = typer.Option(..., envvar="DATABASE_URL"),
    general_admin: str = typer.Option(...),
    source_data_root: Path | None = typer.Option(
        None, "--source-data-root", help="Directory dati della precedente installazione da copiare e ricollocare"
    ),
) -> None:
    with ControlSessionLocal() as control:
        actor = control.scalar(select(GlobalUser).where(GlobalUser.username == general_admin.strip().casefold(), GlobalUser.is_general_admin.is_(True)))
        if not actor:
            raise typer.BadParameter("Amministratore generale non trovato")
        try:
            row = adopt_existing_database(
                control, name=name, slug=slug, database_url=database_url, actor_user_id=actor.id,
                source_data_root=source_data_root,
            )
        except Exception as exc:
            raise typer.BadParameter(str(exc)) from exc
    typer.echo(json.dumps({"id": row.id, "slug": row.slug, "status": row.status.value}, ensure_ascii=False, indent=2))


@congregation_app.command("health")
def congregation_health_command(slug: str) -> None:
    with ControlSessionLocal() as control:
        row = control.scalar(select(Congregation).where(Congregation.slug == slug.strip().casefold()))
        if not row:
            raise typer.BadParameter("Congregazione non trovata")
        result = congregation_health(control, row.id)
    typer.echo(json.dumps(result, ensure_ascii=False, indent=2, default=str))


@congregation_app.command("reset-admin")
def congregation_reset_admin_command(
    slug: str,
    username: str = typer.Option(..., help="Username globale dell’amministratore locale"),
    general_admin: str = typer.Option(..., help="Username dell’amministratore generale autore"),
) -> None:
    with ControlSessionLocal() as control:
        actor = control.scalar(
            select(GlobalUser).where(
                GlobalUser.username == general_admin.strip().casefold(),
                GlobalUser.is_general_admin.is_(True),
            )
        )
        congregation = control.scalar(select(Congregation).where(Congregation.slug == slug.strip().casefold()))
        local_admin = control.scalar(select(GlobalUser).where(GlobalUser.username == username.strip().casefold()))
        if not actor or not congregation or not local_admin:
            raise typer.BadParameter("Amministratore generale, congregazione o amministratore locale non trovato")
        try:
            _row, admin, temporary_password = reset_congregation_admin_password(
                control,
                congregation_id=congregation.id,
                global_user_id=local_admin.id,
                actor_user_id=actor.id,
            )
        except ValueError as exc:
            raise typer.BadParameter(str(exc)) from exc
    typer.echo(json.dumps({
        "congregation": slug.strip().casefold(),
        "admin": admin.username,
        "temporary_password": temporary_password,
        "must_change_password": True,
    }, ensure_ascii=False, indent=2))
    typer.echo("La password temporanea viene mostrata una sola volta e i token locali precedenti sono revocati.", err=True)


@congregation_app.command("set-active")
def congregation_set_active_command(
    slug: str, active: bool = typer.Option(..., "--active/--suspended"), general_admin: str = typer.Option(...)
) -> None:
    with ControlSessionLocal() as control:
        actor = control.scalar(select(GlobalUser).where(GlobalUser.username == general_admin.strip().casefold(), GlobalUser.is_general_admin.is_(True)))
        row = control.scalar(select(Congregation).where(Congregation.slug == slug.strip().casefold()))
        if not actor or not row:
            raise typer.BadParameter("Amministratore generale o congregazione non trovati")
        row = set_congregation_status(control, congregation_id=row.id, active=active, actor_user_id=actor.id)
    typer.echo(json.dumps({"slug": row.slug, "status": row.status.value}, ensure_ascii=False))


@congregation_app.command("migrate-all")
def congregation_migrate_all_command(general_admin: str = typer.Option(...),
                                     backup_verificato: bool = typer.Option(False, "--backup-verificato")) -> None:
    if get_settings().environment.casefold() in {"pilot", "production"} and not backup_verificato:
        raise typer.BadParameter("Arresta le scritture, verifica il ripristino su una copia e indica --backup-verificato")
    with ControlSessionLocal() as control:
        actor = control.scalar(select(GlobalUser).where(GlobalUser.username == general_admin.strip().casefold(), GlobalUser.is_general_admin.is_(True)))
        if not actor:
            raise typer.BadParameter("Amministratore generale non trovato")
        results = upgrade_all_congregations(control, actor_user_id=actor.id)
    typer.echo(json.dumps(results, ensure_ascii=False, indent=2, default=str))
    if any(item["status"] != "ok" for item in results):
        raise typer.Exit(code=2)


@congregation_app.command("notifications-all")
def congregation_notifications_all_command() -> None:
    """Esegue il controllo notifiche su tutte le congregazioni attive."""
    results: list[dict[str, object]] = []
    with ControlSessionLocal() as control:
        rows = control.scalars(
            select(Congregation)
            .where(Congregation.status == "active")
            .order_by(Congregation.slug)
        ).all()
        congregation_ids = [(row.id, row.slug) for row in rows]
    for congregation_id, slug in congregation_ids:
        try:
            with tenant_registry.session(congregation_id) as tenant:
                created = check_overdue(tenant)
            results.append({"congregation": slug, "status": "ok", "created": created})
        except Exception as exc:
            results.append({"congregation": slug, "status": "error", "error": str(exc)})
    typer.echo(json.dumps(results, ensure_ascii=False, indent=2, default=str))
    if any(item["status"] != "ok" for item in results):
        raise typer.Exit(code=2)


@app.command("version")
def version() -> None:
    typer.echo(__version__)


def _resolve_zone_id(db, value: str | None) -> str | None:
    if not value:
        return None
    normalized = value.strip().casefold()
    zones = db.scalars(select(TerritoryZone).order_by(TerritoryZone.name)).all()
    exact = [row for row in zones if row.id == value or row.name.casefold() == normalized]
    if len(exact) == 1:
        return exact[0].id
    partial = [row for row in zones if normalized in row.name.casefold()]
    if len(partial) == 1:
        return partial[0].id
    if not partial:
        raise typer.BadParameter(f"Zona non trovata: {value}")
    names = ", ".join(row.name for row in partial[:8])
    raise typer.BadParameter(f"Zona ambigua: {value}. Corrispondenze: {names}")


@app.command("search")
def search_command(
    query: str = typer.Argument("", help="Testo libero da cercare"),
    zone: str | None = typer.Option(None, "--zone", help="Nome o ID della zona"),
    territory: int | None = typer.Option(None, "--territory", help="Numero territorio"),
    person: str | None = typer.Option(None, "--person", help="Nome persona"),
    address: str | None = typer.Option(None, "--address", help="Via o indirizzo"),
    status: str | None = typer.Option(None, "--status", help="open o completed"),
    book: TerritoryBook = typer.Option(TerritoryBook.ordinary, "--book", help="ordinary o commercial"),
    format: str = typer.Option("table", help="table, json, csv"),
    output: Path | None = typer.Option(None, "--output", "-o"),
    limit: int = typer.Option(50, min=1, max=100),
) -> None:
    dedicated = [territory is not None, person is not None, address is not None]
    if sum(dedicated) > 1:
        raise typer.BadParameter("Usare uno solo tra --territory, --person e --address")
    if status not in {None, "open", "completed"}:
        raise typer.BadParameter("--status deve essere open o completed")

    scopes: set[str] | None = None
    effective_query = query.strip()
    if territory is not None:
        effective_query = str(territory)
        scopes = {"territories"}
    elif person is not None:
        effective_query = person
        scopes = {"people"}
    elif address is not None:
        effective_query = address
        scopes = {"addresses"}
    elif status and not effective_query:
        scopes = {"assignments"}
    elif zone and not effective_query:
        scopes = {"territories"}

    with SessionLocal() as db:
        zone_id = _resolve_zone_id(db, zone)
        results = global_search(
            db,
            query=effective_query,
            zone_id=zone_id,
            status=status,
            book=book,
            limit_per_group=limit,
        )
        if territory is not None:
            results.territories = [row for row in results.territories if row.number == territory]
        if format == "json":
            content = json.dumps(
                search_payload(results, scopes),
                ensure_ascii=False,
                indent=2,
                default=str,
            )
        elif format == "csv":
            content = search_as_csv(results, scopes)
        elif format == "table":
            rows = search_rows(results, scopes)
            lines = ["TIPO\tTERRITORIO\tZONA\tNOME\tSTATO\tDETTAGLI\tID"]
            lines.extend(
                f"{row['type']}\t{row['territory_number']}\t{row['zone']}\t"
                f"{row['name']}\t{row['status']}\t{row['details']}\t{row['id']}"
                for row in rows
            )
            lines.append(f"RISULTATI\t{len(rows)}")
            content = "\n".join(lines)
        else:
            raise typer.BadParameter("Formato non valido: usare table, json o csv")

    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(content, encoding="utf-8")
        typer.echo(str(output))
    else:
        typer.echo(content)


@territory_app.command("add")
def territory_add(
    number: int,
    title: str | None = None,
    book: TerritoryBook = typer.Option(TerritoryBook.ordinary, "--book"),
) -> None:
    with SessionLocal() as db:
        row = create_territory(db, number, title, None, book)
        typer.echo(f"Territorio {row.book.value} creato: {row.number} ({row.id})")


@territory_app.command("list")
def territory_list(book: TerritoryBook = typer.Option(TerritoryBook.ordinary, "--book")) -> None:
    with SessionLocal() as db:
        rows = db.scalars(
            select(Territory).options(selectinload(Territory.zone)).where(Territory.book == book).order_by(Territory.number)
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
    copy: str = typer.Option("physical", help="Supporto ammesso: physical"),
    book: TerritoryBook = typer.Option(TerritoryBook.ordinary, "--book"),
    at: str | None = None,
    campaign: str | None = None,
    tags: list[str] = typer.Option(None, "--tag"),
) -> None:
    with SessionLocal() as db:
        territory_row = db.scalar(select(Territory).where(Territory.number == territory, Territory.book == book))
        person_row = db.scalar(select(Person).where(Person.id == person))
        if not territory_row or not person_row:
            raise typer.BadParameter("Territorio o persona non trovato")
        if copy != "physical":
            raise typer.BadParameter("Le nuove assegnazioni sono esclusivamente cartacee")
        kinds = [copy]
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


@assignment_app.command("integrity")
def assignment_integrity() -> None:
    """Report di sola lettura prima della migrazione RC6."""
    from app.services.movement_integrity import legacy_conflicts

    with SessionLocal() as db:
        conflicts = legacy_conflicts(db.connection())
    typer.echo(json.dumps({
        "conflitti": [{"libro": book.value, "territorio": number, "movimenti": [left, right]}
                     for book, number, left, right in conflicts],
    }, ensure_ascii=False, indent=2))
    if conflicts:
        raise typer.Exit(2)


@circulation_app.command("report")
def circulation_report_command(
    format: str = typer.Option("table", help="table, json, csv, pdf"),
    output: Path | None = typer.Option(None, "--output", "-o"),
    as_of: str | None = typer.Option(None, help="Data/ora ISO del report"),
    zone: str | None = typer.Option(None, "--zone", help="Nome o ID della zona"),
    include_inactive: bool = typer.Option(False, "--include-inactive"),
    book: TerritoryBook = typer.Option(TerritoryBook.ordinary, "--book"),
) -> None:
    when = datetime.fromisoformat(as_of) if as_of else None
    with SessionLocal() as db:
        zone_id = _resolve_zone_id(db, zone)
        report = circulation_report(
            db,
            as_of=when,
            zone_id=zone_id,
            include_inactive=include_inactive,
            book=book,
        )

    if format == "json":
        content: str | bytes = circulation_as_json(report)
    elif format == "csv":
        content = circulation_as_csv(report)
    elif format == "pdf":
        content = circulation_as_pdf(report, timezone_name=get_settings().app_timezone)
    elif format == "table":
        lines = [
            "Territorio\tZona\tUscite 6m\tUscite 12m\tUscite totali\t"
            "Rientri 6m\tRientri 12m\tRientri totali\tAperte"
        ]
        lines.extend(
            f"{row['territory_number']}\t{row['zone_name']}\t{row['checkouts_6m']}\t"
            f"{row['checkouts_12m']}\t{row['checkouts_all_time']}\t{row['returns_6m']}\t"
            f"{row['returns_12m']}\t{row['returns_all_time']}\t{row['open_assignments']}"
            for row in report["territories"]
        )
        totals = report["totals"]
        lines.append(
            f"TOTALE\t\t{totals['checkouts_6m']}\t{totals['checkouts_12m']}\t"
            f"{totals['checkouts_all_time']}\t{totals['returns_6m']}\t"
            f"{totals['returns_12m']}\t{totals['returns_all_time']}\t"
            f"{totals['open_assignments']}"
        )
        content = "\n".join(lines)
    else:
        raise typer.BadParameter("Formato non valido: usare table, json, csv o pdf")

    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            output.write_bytes(content)
        else:
            output.write_text(content, encoding="utf-8")
        typer.echo(str(output))
    elif isinstance(content, bytes):
        raise typer.BadParameter("Il formato PDF richiede --output FILE.pdf")
    else:
        typer.echo(content)


@territory_app.command("availability")
def territory_availability(
    format: str = typer.Option("table", help="table, json"),
    book: TerritoryBook = typer.Option(TerritoryBook.ordinary, "--book"),
) -> None:
    with SessionLocal() as db:
        report = availability_report(db, book=book)
    if format == "json":
        typer.echo(json.dumps(report, ensure_ascii=False, indent=2, default=str))
        return
    typer.echo("Territorio\tUltimo rientro\tGiorni\tStato")
    for row in report["returned_oldest_first"]:
        typer.echo(
            f"{row['territory_number']}\t{row['last_return_at']}\t{row['days_since_return']}\t"
            f"{'Disponibile' if row['available'] else 'Fuori'}"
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
def zone_assign(
    territory: int,
    zone_id: str,
    book: TerritoryBook = typer.Option(TerritoryBook.ordinary, "--book"),
) -> None:
    with SessionLocal() as db:
        territory_row = db.scalar(select(Territory).where(Territory.number == territory, Territory.book == book))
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
    with SessionLocal() as db:
        tenant_slug = db.info.get("congregation_slug")
        readiness = generator_readiness(settings, tenant_slug=tenant_slug)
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
        payload["current_source_fingerprint"] = source_fingerprint(
            settings, configured_paths(settings, tenant_slug=tenant_slug)
        )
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


@maps_app.command("status")
def maps_status() -> None:
    with SessionLocal() as db:
        latest = latest_completed_run(db)
        general, commercial = effective_map_links(db)
        overdue_months = effective_overdue_months(db)
    typer.echo(json.dumps({
        "google_my_maps_general": general,
        "google_my_maps_commercial": commercial,
        "overdue_months": overdue_months,
        "generated_html_available": bool(latest and latest.global_map_path),
        "generated_html_path": latest.global_map_path if latest else None,
    }, ensure_ascii=False, indent=2))


@maps_app.command("set-settings")
def maps_set_settings(
    general_url: str | None = typer.Option(None, "--general-url"),
    commercial_url: str | None = typer.Option(None, "--commercial-url"),
    overdue_months: int | None = typer.Option(None, min=1, max=24),
) -> None:
    with SessionLocal() as db:
        try:
            row = update_tenant_configuration(
                db, actor_user_id=None,
                my_maps_general_url=general_url,
                my_maps_commercial_url=commercial_url,
                overdue_months=overdue_months,
            )
        except ValueError as exc:
            raise typer.BadParameter(str(exc)) from exc
    typer.echo(json.dumps({
        "google_my_maps_general": row.my_maps_general_url,
        "google_my_maps_commercial": row.my_maps_commercial_url,
        "overdue_months": row.overdue_months,
    }, ensure_ascii=False, indent=2))


def _catalog_payload(row: CatalogRevision) -> dict:
    return {
        "id": row.id,
        "book": row.book.value,
        "label": row.label,
        "mode": row.import_mode.value,
        "status": row.status.value,
        "territories": row.territory_count,
        "addresses": row.address_count,
        "families": row.family_count,
        "blocking_errors": row.blocking_error_count,
        "warnings": row.warning_count,
        "hashes": {
            "workbook": row.workbook_sha256,
            "map": row.map_sha256,
            "media": row.media_archive_sha256,
        },
        "validation": row.validation_report,
        "diff": row.diff_report,
        "backup_path": row.backup_path,
    }


@catalog_app.command("import")
def catalog_import_command(
    workbook: Path = typer.Option(..., "--workbook", exists=True, file_okay=True, dir_okay=False),
    map_html: Path = typer.Option(..., "--map", exists=True, file_okay=True, dir_okay=False),
    media: list[Path] = typer.Option(..., "--media", exists=True, file_okay=True, dir_okay=False),
    label: str = typer.Option(..., "--label"),
    book: TerritoryBook = typer.Option(TerritoryBook.ordinary, "--book"),
    mode: CatalogImportMode = typer.Option(CatalogImportMode.initial, "--mode"),
    publish: bool = typer.Option(False, "--publish"),
) -> None:
    with SessionLocal() as db:
        try:
            revision = create_revision(db, book=book, mode=mode, label=label, actor_user_id=None)
            with workbook.open("rb") as stream:
                store_upload(revision, source=stream, original_name=workbook.name, role="workbook")
            with map_html.open("rb") as stream:
                store_upload(revision, source=stream, original_name=map_html.name, role="map")
            for path in media:
                with path.open("rb") as stream:
                    store_upload(revision, source=stream, original_name=path.name, role="media")
            db.commit()
            revision = validate_revision(db, revision.id, actor_user_id=None)
            if publish and revision.blocking_error_count == 0:
                revision = publish_revision(db, revision.id, actor_user_id=None, confirmed=True)
        except CatalogImportError as exc:
            typer.echo(json.dumps({"error": {"code": exc.code, "message": str(exc)}}, ensure_ascii=False), err=True)
            raise typer.Exit(code=2) from exc
    typer.echo(json.dumps(_catalog_payload(revision), ensure_ascii=False, indent=2, default=str))


@catalog_app.command("validate")
def catalog_validate_command(
    revision_id: str,
    require_media: bool = typer.Option(True, "--require-media/--allow-missing-media"),
) -> None:
    with SessionLocal() as db:
        try:
            row = validate_revision(db, revision_id, actor_user_id=None, require_media=require_media)
        except CatalogImportError as exc:
            raise typer.BadParameter(str(exc)) from exc
    typer.echo(json.dumps(_catalog_payload(row), ensure_ascii=False, indent=2, default=str))


@catalog_app.command("preview")
def catalog_preview_command(revision_id: str) -> None:
    with SessionLocal() as db:
        row = db.get(CatalogRevision, revision_id)
        if not row:
            raise typer.BadParameter("Revisione non trovata")
        payload = _catalog_payload(row)
    typer.echo(json.dumps(payload, ensure_ascii=False, indent=2, default=str))


@catalog_app.command("publish")
def catalog_publish_command(
    revision_id: str,
    confirm: bool = typer.Option(False, "--confirm", help="Conferma esplicita della pubblicazione"),
) -> None:
    with SessionLocal() as db:
        try:
            row = publish_revision(db, revision_id, actor_user_id=None, confirmed=confirm)
        except CatalogImportError as exc:
            raise typer.BadParameter(str(exc)) from exc
    typer.echo(json.dumps(_catalog_payload(row), ensure_ascii=False, indent=2, default=str))


@catalog_app.command("revisions")
def catalog_revisions_command(
    book: TerritoryBook | None = typer.Option(None, "--book"),
    limit: int = typer.Option(50, min=1, max=200),
) -> None:
    with SessionLocal() as db:
        statement = select(CatalogRevision).order_by(CatalogRevision.created_at.desc()).limit(limit)
        if book:
            statement = statement.where(CatalogRevision.book == book)
        rows = db.scalars(statement).all()
    typer.echo(json.dumps([_catalog_payload(row) for row in rows], ensure_ascii=False, indent=2, default=str))


@catalog_app.command("rollback")
def catalog_rollback_command(
    revision_id: str,
    confirm: bool = typer.Option(False, "--confirm"),
) -> None:
    with SessionLocal() as db:
        try:
            row = rollback_revision(db, revision_id, actor_user_id=None, confirmed=confirm)
        except CatalogImportError as exc:
            raise typer.BadParameter(str(exc)) from exc
    typer.echo(json.dumps(_catalog_payload(row), ensure_ascii=False, indent=2, default=str))


@territory_app.command("navigation-set")
def territory_navigation_set(
    territory_id: str,
    latitude: float = typer.Option(..., min=-90, max=90),
    longitude: float = typer.Option(..., min=-180, max=180),
    address: str | None = typer.Option(None),
) -> None:
    with SessionLocal() as db:
        territory = db.get(Territory, territory_id)
        if not territory:
            raise typer.BadParameter("Territorio non trovato")
        territory.start_latitude = latitude
        territory.start_longitude = longitude
        territory.start_address = address
        territory.start_source = "manual"
        db.commit()
    typer.echo(json.dumps({"territory_id": territory_id, "latitude": latitude, "longitude": longitude, "address": address}, ensure_ascii=False))


@share_app.command("create")
def share_create_command(
    territory_id: str,
    duration_hours: int = typer.Option(24, min=1, max=720),
    content_mode: str = typer.Option("image"),
    download_allowed: bool = typer.Option(False, "--download/--no-download"),
    include_addresses: bool = typer.Option(False, "--include-addresses/--no-addresses"),
    base_url: str = typer.Option("https://localhost"),
) -> None:
    with SessionLocal() as db:
        try:
            row, token = create_share_link(
                db,
                territory_id=territory_id,
                actor_user_id=None,
                duration_hours=duration_hours,
                content_mode=content_mode,
                download_allowed=download_allowed,
                include_addresses=include_addresses,
            )
        except ValueError as exc:
            raise typer.BadParameter(str(exc)) from exc
    typer.echo(json.dumps({"id": row.id, "url": base_url.rstrip("/") + "/territories/share/" + token, "expires_at": row.expires_at}, ensure_ascii=False, indent=2, default=str))


@share_app.command("list")
def share_list_command(territory_id: str) -> None:
    with SessionLocal() as db:
        rows = db.scalars(select(TerritoryShareLink).where(TerritoryShareLink.territory_id == territory_id).order_by(TerritoryShareLink.created_at.desc())).all()
    typer.echo(json.dumps([{"id": row.id, "prefix": row.token_prefix, "expires_at": row.expires_at, "revoked_at": row.revoked_at, "access_count": row.access_count} for row in rows], ensure_ascii=False, indent=2, default=str))


@share_app.command("revoke")
def share_revoke_command(share_id: str) -> None:
    with SessionLocal() as db:
        try:
            row = revoke_share_link(db, share_id, actor_user_id=None)
        except ValueError as exc:
            raise typer.BadParameter(str(exc)) from exc
    typer.echo(json.dumps({"id": row.id, "revoked_at": row.revoked_at}, ensure_ascii=False, default=str))


@app.command("doctor")
def doctor(ctx: typer.Context) -> None:
    from app.services.diagnostics import diagnose

    try:
        report = diagnose(get_settings(), ctx.obj)
    except (OSError, SQLAlchemyError):
        typer.echo("Database assente, non raggiungibile o con schema incompleto.", err=True)
        raise typer.Exit(1) from None
    except (RuntimeError, ValueError):
        typer.echo("Configurazione o congregazione non disponibile per la diagnostica.", err=True)
        raise typer.Exit(1) from None
    typer.echo(json.dumps(report, indent=2, ensure_ascii=False))


@v2_app.command("preview")
def v2_preview_command(
    path: Path = typer.Argument(..., help="Esportazione JSON originale V2"),
    copy: str = typer.Option(..., "--copy", help="physical o digital: il JSON V2 non lo indica"),
    name_map: Path | None = typer.Option(None, "--name-map", help="Mappa JSON alias -> nome verificato"),
    accept_name_variants: bool = typer.Option(False, "--accept-name-variants"),
    archive_missing_closed: bool = typer.Option(False, "--archive-missing-closed"),
    create_missing_open: bool = typer.Option(False, "--create-missing-open"),
) -> None:
    from app.services.legacy_v2_import import preview_v2_register, V2ImportError, MAX_FILE_BYTES
    from app.models import CopyKind
    try:
        kind = CopyKind(copy)
        if path.stat().st_size > MAX_FILE_BYTES:
            raise V2ImportError("File eccessivamente grande")
        raw = path.read_bytes()
        names = json.loads(name_map.read_text(encoding="utf-8")) if name_map else None
        if names is not None and not isinstance(names, dict):
            raise V2ImportError("La mappa nominativi deve essere un oggetto JSON")
        with SessionLocal() as db:
            plan = preview_v2_register(
                raw, db=db, copy_kind=kind, name_map=names,
                accept_name_variants=accept_name_variants,
                archive_missing_closed=archive_missing_closed,
                create_missing_open=create_missing_open,
            )
        typer.echo(json.dumps(plan.summary(), ensure_ascii=False, indent=2))
        if not plan.ready:
            raise typer.Exit(2)
    except (V2ImportError, ValueError, OSError) as exc:
        typer.echo("Errore: " + str(exc), err=True)
        raise typer.Exit(2) from exc


@v2_app.command("apply")
def v2_apply_command(
    path: Path = typer.Argument(..., help="Esportazione JSON originale V2"),
    copy: str = typer.Option(..., "--copy"),
    actor: str = typer.Option(..., "--actor", help="Username admin locale responsabile"),
    confirm: str = typer.Option(..., "--confirm", help="Richiede esattamente IMPORTA-V2"),
    name_map: Path | None = typer.Option(None, "--name-map"),
    accept_name_variants: bool = typer.Option(False, "--accept-name-variants"),
    archive_missing_closed: bool = typer.Option(False, "--archive-missing-closed"),
    create_missing_open: bool = typer.Option(False, "--create-missing-open"),
) -> None:
    from app.services.legacy_v2_import import import_v2_register, V2ImportError, MAX_FILE_BYTES
    from app.models import CopyKind
    if confirm != "IMPORTA-V2":
        raise typer.BadParameter("Conferma esplicita richiesta: --confirm IMPORTA-V2")
    try:
        kind = CopyKind(copy)
        if path.stat().st_size > MAX_FILE_BYTES:
            raise V2ImportError("File eccessivamente grande")
        raw = path.read_bytes()
        names = json.loads(name_map.read_text(encoding="utf-8")) if name_map else None
        if names is not None and not isinstance(names, dict):
            raise V2ImportError("La mappa nominativi deve essere un oggetto JSON")
        with SessionLocal() as db:
            user = db.scalar(select(User).where(User.username == actor.strip().casefold()))
            if not user or not user.is_active or not user.has_role("admin", "congregation_admin"):
                raise V2ImportError("Utente admin locale attivo non trovato")
            plan = import_v2_register(
                db, raw, copy_kind=kind, actor_user_id=user.id, name_map=names,
                accept_name_variants=accept_name_variants,
                archive_missing_closed=archive_missing_closed,
                create_missing_open=create_missing_open,
            )
        typer.echo(json.dumps(plan.summary(), ensure_ascii=False, indent=2))
    except (V2ImportError, ValueError, OSError) as exc:
        typer.echo("Importazione annullata: " + str(exc), err=True)
        raise typer.Exit(2) from exc


@catalog_app.command("seed-bundled")
def catalog_seed_bundled_command(
    actor: str = typer.Option(..., "--actor", help="Amministratore locale responsabile"),
    confirm: str = typer.Option(..., "--confirm", help="Richiede IMPORTA-209"),
) -> None:
    """Popola il libro ordinario con le schede 1..209 fornite (PDF+Excel).

    In caso di ripetizione controlla i dati già presenti; non li sovrascrive.
    In multi-tenant richiede --congregation CODICE a livello CLI.
    """
    if confirm != "IMPORTA-209":
        raise typer.BadParameter("Conferma richiesta: --confirm IMPORTA-209")
    from app.services.bulk_territories import import_pdf_sheets, import_territory_workbook, BulkImportError
    from app.models import TerritoryAsset, TerritoryAddress, TerritoryBook
    data = Path(__file__).resolve().parent.parent / "DATI_TERRITORI"
    pdf = data / "Territori_Stamperia_OK.pdf"
    xlsx = data / "Territori_Stamperia_209_Excel.xlsx"
    if not (pdf.is_file() and xlsx.is_file()):
        raise typer.BadParameter("Dati allegati non trovati; utilizzare il pacchetto COMPLETO")
    with SessionLocal() as db:
        admin_user = db.scalar(select(User).where(User.username == actor.strip().casefold()))
        if admin_user is None or not admin_user.is_active or not admin_user.has_role("admin", "congregation_admin"):
            raise typer.BadParameter("Amministratore locale valido non trovato")
        numbers = set(db.scalars(select(Territory.number).where(
            Territory.book == TerritoryBook.ordinary, Territory.is_active.is_(True))).all())
        if not numbers:
            with pdf.open("rb") as source:
                result = import_pdf_sheets(db, source=source, filename=pdf.name,
                    book=TerritoryBook.ordinary, first_number=1, update_existing=False,
                    actor_user_id=admin_user.id)
            typer.echo(f"Import PDF: {result['created']} territori creati, 2 immagini ciascuno")
        elif numbers != set(range(1, 210)):
            raise typer.BadParameter("Sono presenti numeri ordinari diversi da 1..209: NON sovrascrivere")
        else:
            types = set(db.execute(select(Territory.number, TerritoryAsset.kind)
                .join(TerritoryAsset, TerritoryAsset.territory_id == Territory.id)
                .where(Territory.book == TerritoryBook.ordinary, TerritoryAsset.is_published.is_(True))).all())
            from app.models import TerritoryAssetKind
            if not all((i, kind) in types for i in range(1, 210) for kind in
                (TerritoryAssetKind.image_front, TerritoryAssetKind.image_back)):
                raise typer.BadParameter("Catalogo parzialmente caricato: verificare le immagini manualmente")
            typer.echo("PDF: 209 territori e 418 immagini già presenti, nessuna sovrascrittura")
        existing = db.scalar(select(__import__('sqlalchemy', fromlist=['func']).func.count()).select_from(TerritoryAddress).join(Territory, Territory.id == TerritoryAddress.territory_id).where(Territory.book == TerritoryBook.ordinary, Territory.is_active.is_(True))) or 0
        if existing:
            if existing != 1158:
                raise typer.BadParameter("Gli indirizzi esistenti non corrispondono al pacchetto: nessuna modifica")
            typer.echo("Excel: 1158 indirizzi già presenti; nessuna sovrascrittura")
        else:
            with xlsx.open("rb") as source:
                result = import_territory_workbook(db, source=source, filename=xlsx.name,
                    book=TerritoryBook.ordinary, actor_user_id=admin_user.id)
            typer.echo(f"Excel: {result['addresses']} indirizzi, {result['families']} famiglie")
    typer.echo("Catalogo ordinario verificato. Assegnare le zone con il ruolo admin.")


if __name__ == "__main__":
    app()
