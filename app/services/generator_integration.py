from __future__ import annotations

from app.tenant_context import current_congregation_slug
from app.tenancy import current_tenant_data_root, tenant_data_root_for_session
import hashlib
import json
import re
import shutil
import subprocess
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.models import (
    Assignment,
    CopyKind,
    GenerationMode,
    GenerationRun,
    GenerationStatus,
    Territory,
    TerritoryAddress,
    TerritoryBook,
    TerritoryCopy,
    TerritoryDocumentVersion,
)
from app.services.audit import record_audit
from app.services.generator_maps import write_mesh_maps
from app.services.territory_zones import DEFAULT_ZONE_NAME, ensure_zone, normalize_zone_name


class GeneratorIntegrationError(RuntimeError):
    code = "GENERATOR_INTEGRATION_ERROR"


class GeneratorConfigurationError(GeneratorIntegrationError):
    code = "GENERATOR_CONFIGURATION_INVALID"


class GeneratorResetBlocked(GeneratorIntegrationError):
    code = "GENERATOR_RESET_BLOCKED_BY_HISTORY"


class IncrementalReconciliationRequired(GeneratorIntegrationError):
    code = "GENERATOR_INCREMENTAL_RECONCILIATION_REQUIRED"


@dataclass(frozen=True)
class GeneratorPaths:
    script: Path
    input: Path
    config: Path
    graph: Path
    seed_cache: Path
    walking_cache: Path


@dataclass(frozen=True)
class ProcessResult:
    workbook_path: Path
    log_path: Path
    stdout: str
    stderr: str
    generator_version: str | None


Runner = Callable[[Settings, GeneratorPaths, Path], ProcessResult]


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _absolute(path: Path) -> Path:
    return path.expanduser().resolve()


def configured_paths(settings: Settings | None = None, *, tenant_slug: str | None = None) -> GeneratorPaths:
    settings = settings or get_settings()
    if settings.multi_tenant_enabled:
        slug = tenant_slug or current_congregation_slug()
        if not slug:
            raise GeneratorConfigurationError("Congregazione non disponibile per i file privati del Generatore.")
        private_root = (settings.generator_private_root / slug).expanduser().resolve()
        values = {
            "script": settings.generator_script,
            "input": private_root / "Censimento.xlsx",
            "config": private_root / "config_locale.json",
            "graph": private_root / "rete_pedonale.graphml",
            "seed_cache": private_root / "geocodifica_cache.sqlite",
            "walking_cache": private_root / "distanze_pedonali.npz",
        }
    else:
        values = {
            "script": settings.generator_script,
            "input": settings.generator_input,
            "config": settings.generator_config,
            "graph": settings.generator_graph,
            "seed_cache": settings.generator_seed_cache,
            "walking_cache": settings.generator_walking_cache,
        }
    missing_config = [name for name, value in values.items() if value is None]
    if missing_config:
        raise GeneratorConfigurationError(
            "Percorsi del generatore non configurati: " + ", ".join(sorted(missing_config))
        )
    paths = GeneratorPaths(**{name: _absolute(value) for name, value in values.items()})  # type: ignore[arg-type]
    missing_files = [name for name, value in paths.__dict__.items() if not value.is_file()]
    if missing_files:
        details = ", ".join(f"{name}={getattr(paths, name)}" for name in missing_files)
        raise GeneratorConfigurationError(f"File del generatore mancanti: {details}")
    return paths


def generator_readiness(settings: Settings | None = None, *, tenant_slug: str | None = None) -> dict[str, Any]:
    settings = settings or get_settings()
    configured: dict[str, Any] = {
        "enabled": settings.generator_enabled,
        "python": settings.generator_python,
        "auto_mode": settings.generator_auto_mode,
    }
    try:
        paths = configured_paths(settings, tenant_slug=tenant_slug)
    except GeneratorConfigurationError as exc:
        configured.update({"ready": False, "error": str(exc), "paths": {}})
        return configured
    configured.update(
        {
            "ready": bool(settings.generator_enabled),
            "error": None if settings.generator_enabled else "Integrazione disabilitata da configurazione.",
            "paths": {name: str(value) for name, value in paths.__dict__.items()},
        }
    )
    return configured


def _hash_file(hasher: hashlib._Hash, label: str, path: Path) -> None:
    hasher.update(label.encode("utf-8"))
    hasher.update(b"\0")
    hasher.update(str(path).encode("utf-8"))
    hasher.update(b"\0")
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(chunk)


def source_fingerprint(settings: Settings | None = None, paths: GeneratorPaths | None = None) -> str:
    settings = settings or get_settings()
    paths = paths or configured_paths(settings)
    hasher = hashlib.sha256()
    for name in ("script", "input", "config", "graph", "seed_cache", "walking_cache"):
        _hash_file(hasher, name, getattr(paths, name))
    options = {
        "sheet": settings.generator_sheet,
        "city": settings.generator_city,
        "country": settings.generator_country,
        "allow_suspicious": settings.generator_allow_suspicious,
    }
    hasher.update(json.dumps(options, sort_keys=True, ensure_ascii=False).encode("utf-8"))
    return hasher.hexdigest()


def _detect_generator_version(script: Path) -> str | None:
    text = script.read_text(encoding="utf-8", errors="replace")[:20000]
    match = re.search(r"^VERSION\s*=\s*[\"']([^\"']+)", text, flags=re.MULTILINE)
    return match.group(1) if match else None


def run_generator_process(settings: Settings, paths: GeneratorPaths, output_dir: Path) -> ProcessResult:
    output_dir.mkdir(parents=True, exist_ok=True)
    workbook_path = output_dir / "Territori_generati.xlsx"
    transient_map = output_dir / "_mappa_generatore_non_esposta.html"
    log_path = output_dir / "generatore.log.txt"
    cache_path = output_dir / "geocodifica_cache.sqlite"
    shutil.copy2(paths.seed_cache, cache_path)

    command = [
        settings.generator_python,
        str(paths.script),
        str(paths.input),
        "--sheet",
        settings.generator_sheet,
        "--config",
        str(paths.config),
        "--graph",
        str(paths.graph),
        "--seed-cache",
        str(paths.seed_cache),
        "--cache",
        str(cache_path),
        "--walking-cache",
        str(paths.walking_cache),
        "--output",
        str(workbook_path),
        "--map-output",
        str(transient_map),
        "--log",
        str(log_path),
        "--city",
        settings.generator_city,
        "--country",
        settings.generator_country,
    ]
    if settings.generator_allow_suspicious:
        command.append("--allow-suspicious")

    completed = subprocess.run(
        command,
        cwd=str(paths.script.parent),
        capture_output=True,
        text=True,
        timeout=settings.generator_timeout_seconds,
        check=False,
    )
    process_log = output_dir / "processo_generatore.log.txt"
    process_log.write_text(
        "COMANDO\n"
        + " ".join(command)
        + "\n\nSTDOUT\n"
        + completed.stdout
        + "\n\nSTDERR\n"
        + completed.stderr,
        encoding="utf-8",
    )
    # La mappa originale V13 usa risorse Internet. LMT genera una mappa autonoma e
    # cancella quella transitoria per rispettare il requisito local-only.
    transient_map.unlink(missing_ok=True)
    if completed.returncode != 0:
        message = completed.stderr.strip() or completed.stdout.strip() or f"exit code {completed.returncode}"
        raise GeneratorIntegrationError(f"Il Generatore di Territori è terminato con errore: {message}")
    if not workbook_path.is_file() or not log_path.is_file():
        raise GeneratorIntegrationError("Il generatore non ha prodotto gli output attesi.")
    return ProcessResult(
        workbook_path=workbook_path,
        log_path=log_path,
        stdout=completed.stdout,
        stderr=completed.stderr,
        generator_version=_detect_generator_version(paths.script),
    )


def _clean(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, str):
        return value.strip()
    return value


def _as_bool_porter(value: Any) -> bool:
    normalized = str(value or "").strip().casefold()
    return normalized in {"sì", "si", "yes", "y", "true", "1"}


def _address_source_key(row: dict[str, Any]) -> str:
    stable = "|".join(
        [
            str(row.get("zone") or "").strip().casefold(),
            str(row.get("full_address") or "").strip().casefold(),
            f"{float(row['latitude']):.7f}",
            f"{float(row['longitude']):.7f}",
        ]
    )
    return hashlib.sha256(stable.encode("utf-8")).hexdigest()


def _read_table(ws) -> list[dict[str, Any]]:
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return []
    headers = [str(value).strip() if value is not None else "" for value in rows[0]]
    result: list[dict[str, Any]] = []
    for values in rows[1:]:
        if not any(value is not None for value in values):
            continue
        result.append({header: _clean(value) for header, value in zip(headers, values) if header})
    return result


def _territory_book_from_values(*values: Any) -> TerritoryBook:
    text = " ".join(str(value or "") for value in values).casefold()
    return TerritoryBook.commercial if "commercial" in text else TerritoryBook.ordinary


def _summary_book(row: dict[str, Any]) -> TerritoryBook:
    return _territory_book_from_values(
        row.get("Libro"),
        row.get("Tipo"),
        row.get("Categoria"),
        row.get("Tag"),
        row.get("Tags"),
        row.get("Speciale"),
        row.get("Stato"),
    )


def _sheet_identity(sheet_name: str) -> tuple[TerritoryBook, int] | None:
    patterns = (
        (r"Territorio\s+commerciale\s+(\d+)", TerritoryBook.commercial),
        (r"Commerciale\s+(\d+)", TerritoryBook.commercial),
        (r"Territorio\s+(\d+)\s+commerciale", TerritoryBook.commercial),
        (r"Territorio\s+(\d+)", TerritoryBook.ordinary),
    )
    for pattern, book in patterns:
        match = re.fullmatch(pattern, sheet_name, flags=re.IGNORECASE)
        if match:
            return book, int(match.group(1))
    return None


def parse_generated_workbook(workbook_path: Path) -> list[dict[str, Any]]:
    workbook = load_workbook(workbook_path, read_only=True, data_only=True)
    try:
        if "Riepilogo" not in workbook.sheetnames:
            raise GeneratorIntegrationError("Foglio 'Riepilogo' mancante nell'output del generatore.")
        summary_rows = _read_table(workbook["Riepilogo"])
        summaries: dict[tuple[TerritoryBook, int], dict[str, Any]] = {}
        summaries_by_number: dict[int, list[tuple[TerritoryBook, dict[str, Any]]]] = {}
        for row in summary_rows:
            if row.get("Territorio") is None:
                continue
            number = int(row["Territorio"])
            book = _summary_book(row)
            key = (book, number)
            if key in summaries:
                raise GeneratorIntegrationError(
                    f"Territorio duplicato nel riepilogo: {book.value} {number}."
                )
            summaries[key] = row
            summaries_by_number.setdefault(number, []).append((book, row))

        territories: list[dict[str, Any]] = []
        for sheet_name in workbook.sheetnames:
            identity = _sheet_identity(sheet_name)
            if identity is None:
                continue
            sheet_book, number = identity
            summary = summaries.get((sheet_book, number))
            if summary is None:
                candidates = summaries_by_number.get(number, [])
                if len(candidates) == 1:
                    # Un solo riepilogo esplicito può classificare anche un foglio
                    # dal nome generico, per esempio "Territorio 001" + Tipo=Commerciale.
                    _, summary = candidates[0]
            if summary is not None:
                # Il tag esplicito nel riepilogo ha precedenza sul nome del foglio.
                book = _summary_book(summary)
            else:
                book = sheet_book

            source_rows = _read_table(workbook[sheet_name])
            addresses: list[dict[str, Any]] = []
            for source in source_rows:
                try:
                    record = {
                        "sequence": int(source["Ordine"]),
                        "zone": source.get("Zona"),
                        "street": source.get("Via"),
                        "civic": str(source.get("Civico") or ""),
                        "full_address": str(source["Indirizzo completo"]),
                        "families": int(source.get("N. famiglie") or 0),
                        "has_porter": _as_bool_porter(source.get("Portiere")),
                        "notes": source.get("Note"),
                        "latitude": float(source["lat"]),
                        "longitude": float(source["lon"]),
                        "geocoding": source.get("Geocodifica"),
                    }
                except (KeyError, TypeError, ValueError) as exc:
                    raise GeneratorIntegrationError(
                        f"Riga non valida nel foglio {sheet_name}: {source}"
                    ) from exc
                record["source_key"] = _address_source_key(record)
                addresses.append(record)
            summary = summary or {}
            label = "commerciale" if book == TerritoryBook.commercial else "ordinario"
            territories.append(
                {
                    "number": number,
                    "book": book.value,
                    "title": f"Territorio {label} {number:03d}",
                    "families": int(summary.get("Famiglie") or sum(row["families"] for row in addresses)),
                    "address_count": int(summary.get("Civici") or len(addresses)),
                    "quality": summary.get("Qualità"),
                    "status": summary.get("Stato"),
                    "route_km": float(summary["Percorso esterno km"]) if summary.get("Percorso esterno km") is not None else None,
                    "walking_diameter_km": float(summary["Diametro pedonale km"]) if summary.get("Diametro pedonale km") is not None else None,
                    "addresses": sorted(addresses, key=lambda item: item["sequence"]),
                }
            )
        territories.sort(key=lambda item: (item["book"], item["number"]))
        if not territories:
            raise GeneratorIntegrationError("Nessun foglio territorio trovato nell'output del generatore.")
        identities = {(item["book"], item["number"]) for item in territories}
        if len(identities) != len(territories):
            raise GeneratorIntegrationError("Numeri territorio duplicati nello stesso libro mastro.")
        return territories
    finally:
        workbook.close()


def _write_territory_workbook(territory: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook = Workbook()
    ws = workbook.active
    book = str(territory.get("book") or "ordinary")
    prefix = "Comm" if book == "commercial" else "Territorio"
    ws.title = f"{prefix} {int(territory['number']):03d}"
    headers = [
        "Ordine",
        "Zona",
        "Via",
        "Civico",
        "Indirizzo completo",
        "N. famiglie",
        "Portiere",
        "Note",
        "lat",
        "lon",
        "Geocodifica",
    ]
    ws.append(headers)
    for row in territory["addresses"]:
        ws.append(
            [
                row["sequence"],
                row["zone"],
                row["street"],
                row["civic"],
                row["full_address"],
                row["families"],
                "Sì" if row["has_porter"] else "No",
                row["notes"],
                row["latitude"],
                row["longitude"],
                row["geocoding"],
            ]
        )
    dark = PatternFill("solid", fgColor="17324D")
    white_font = Font(color="FFFFFF", bold=True)
    thin = Side(style="thin", color="D6DEE8")
    for cell in ws[1]:
        cell.fill = dark
        cell.font = white_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = Border(bottom=thin)
    widths = [9, 15, 30, 10, 38, 12, 10, 28, 13, 13, 24]
    for index, width in enumerate(widths, start=1):
        ws.column_dimensions[chr(64 + index)].width = width
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cell.border = Border(bottom=Side(style="hair", color="E5E7EB"))
    workbook.save(path)
    workbook.close()


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _prepare_runtime_documents(
    territories: list[dict[str, Any]], output_dir: Path
) -> tuple[Path, dict[str, dict[str, Path]]]:
    global_map, maps = write_mesh_maps(territories, output_dir)
    tables_dir = output_dir / "territori" / "tabelle"
    documents: dict[str, dict[str, Path]] = {}
    for territory in territories:
        number = int(territory["number"])
        book = str(territory.get("book") or "ordinary")
        token = f"{book}-{number}"
        table = tables_dir / f"territorio_{book}_{number:03d}.xlsx"
        _write_territory_workbook(territory, table)
        documents[token] = {"map": maps[token], "table": table}
    return global_map, documents


def _canonical_zone_label(value: str | None) -> str:
    clean = " ".join(str(value or "").split())
    if not clean:
        return DEFAULT_ZONE_NAME
    if clean.casefold().startswith("zona "):
        return clean
    return f"Zona {clean}"


def _dominant_zone_name(addresses: list[dict[str, Any]]) -> str:
    labels = [_canonical_zone_label(row.get("zone")) for row in addresses if row.get("zone")]
    if not labels:
        return DEFAULT_ZONE_NAME
    counts = Counter(normalize_zone_name(label) for label in labels)
    winner = sorted(counts, key=lambda key: (-counts[key], key))[0]
    return sorted((label for label in labels if normalize_zone_name(label) == winner), key=str.casefold)[0]


def _assert_bootstrap_reset_allowed(db: Session) -> None:
    count = db.scalar(select(func.count()).select_from(Assignment)) or 0
    if count:
        raise GeneratorResetBlocked(
            "Il reset iniziale è consentito solo prima della prima uscita. "
            "Sono già presenti assegnazioni: serve il riconciliatore incrementale futuro."
        )


def _replace_catalog(
    db: Session,
    run: GenerationRun,
    territories: list[dict[str, Any]],
    documents: dict[str, dict[str, Path]],
    actor_user_id: str | None,
) -> dict[str, int]:
    _assert_bootstrap_reset_allowed(db)
    for current in db.scalars(select(Territory)).all():
        db.delete(current)
    db.flush()

    address_total = 0
    family_total = 0
    for item in territories:
        number = int(item["number"])
        zone = ensure_zone(
            db,
            name=_dominant_zone_name(item["addresses"]),
            actor_user_id=actor_user_id,
            audit_creation=True,
        )
        book = TerritoryBook(str(item.get("book") or TerritoryBook.ordinary.value))
        territory = Territory(
            number=number,
            book=book,
            zone_id=zone.id,
            title=item.get("title"),
            source_generation_run_id=run.id,
            family_count=int(item.get("families") or 0),
            address_count=int(item.get("address_count") or len(item["addresses"])),
            quality=item.get("quality"),
            source_status=item.get("status"),
            route_km=item.get("route_km"),
            walking_diameter_km=item.get("walking_diameter_km"),
        )
        territory.copies = [TerritoryCopy(kind=CopyKind.physical), TerritoryCopy(kind=CopyKind.digital)]
        db.add(territory)
        db.flush()
        doc = documents[f"{book.value}-{number}"]
        territory.documents.append(
            TerritoryDocumentVersion(
                version=1,
                map_path=str(doc["map"]),
                table_path=str(doc["table"]),
                sha256=_sha256(doc["map"]),
                is_published=True,
                generation_run_id=run.id,
                created_by_user_id=actor_user_id,
            )
        )
        for row in item["addresses"]:
            territory.addresses.append(
                TerritoryAddress(
                    generation_run_id=run.id,
                    source_key=row["source_key"],
                    sequence=row["sequence"],
                    zone=row.get("zone"),
                    street=row.get("street"),
                    civic=row.get("civic"),
                    full_address=row["full_address"],
                    families=row["families"],
                    has_porter=row["has_porter"],
                    notes=row.get("notes"),
                    latitude=row["latitude"],
                    longitude=row["longitude"],
                    geocoding=row.get("geocoding"),
                )
            )
        address_total += len(item["addresses"])
        family_total += int(item.get("families") or 0)
    record_audit(
        db,
        actor_user_id=actor_user_id,
        action="generator.bootstrap_reset",
        entity_type="generation_run",
        entity_id=run.id,
        payload={
            "territories": len(territories),
            "ordinary_territories": sum(item.get("book") != "commercial" for item in territories),
            "commercial_territories": sum(item.get("book") == "commercial" for item in territories),
            "addresses": address_total,
            "families": family_total,
        },
    )
    return {
        "territories": len(territories),
        "ordinary_territories": sum(item.get("book") != "commercial" for item in territories),
        "commercial_territories": sum(item.get("book") == "commercial" for item in territories),
        "addresses": address_total,
        "families": family_total,
    }


def latest_completed_run(db: Session) -> GenerationRun | None:
    return db.scalar(
        select(GenerationRun)
        .where(GenerationRun.status == GenerationStatus.completed)
        .order_by(GenerationRun.completed_at.desc(), GenerationRun.started_at.desc())
    )


def run_generation(
    db: Session,
    *,
    actor_user_id: str | None,
    mode: GenerationMode = GenerationMode.bootstrap_reset,
    if_changed: bool = False,
    force: bool = False,
    settings: Settings | None = None,
    runner: Runner = run_generator_process,
) -> tuple[GenerationRun, bool]:
    settings = settings or get_settings()
    if not settings.generator_enabled:
        raise GeneratorConfigurationError("Integrazione Generatore di Territori disabilitata.")
    if mode == GenerationMode.incremental:
        raise IncrementalReconciliationRequired(
            "Il riconciliatore incrementale non è ancora implementato. "
            "La baseline attuale consente solo bootstrap_reset prima dell'uso operativo."
        )
    paths = configured_paths(settings, tenant_slug=db.info.get("congregation_slug"))
    fingerprint = source_fingerprint(settings, paths)
    previous = latest_completed_run(db)
    if if_changed and not force and previous and previous.source_fingerprint == fingerprint:
        skipped = GenerationRun(
            status=GenerationStatus.skipped,
            mode=mode,
            generator_version=previous.generator_version,
            source_path=str(paths.input),
            source_fingerprint=fingerprint,
            started_at=_utcnow(),
            completed_at=_utcnow(),
            report={"reason": "source_unchanged", "previous_run_id": previous.id},
            created_by_user_id=actor_user_id,
        )
        db.add(skipped)
        db.commit()
        return skipped, False

    _assert_bootstrap_reset_allowed(db)
    run = GenerationRun(
        status=GenerationStatus.running,
        mode=mode,
        source_path=str(paths.input),
        source_fingerprint=fingerprint,
        started_at=_utcnow(),
        created_by_user_id=actor_user_id,
    )
    db.add(run)
    db.commit()
    output_dir = (tenant_data_root_for_session(db) / "generator_runs" / f"{run.started_at:%Y%m%dT%H%M%SZ}_{run.id}").resolve()
    run.output_dir = str(output_dir)
    db.commit()

    try:
        process = runner(settings, paths, output_dir)
        territories = parse_generated_workbook(process.workbook_path)
        global_map, documents = _prepare_runtime_documents(territories, output_dir)
        report = _replace_catalog(db, run, territories, documents, actor_user_id)
        run.status = GenerationStatus.completed
        run.completed_at = _utcnow()
        run.generator_version = process.generator_version
        run.workbook_path = str(process.workbook_path)
        run.global_map_path = str(global_map)
        run.log_path = str(process.log_path)
        run.report = {
            **report,
            "source_fingerprint": fingerprint,
            "source_input_sha256": _sha256(paths.input),
            "workbook_sha256": _sha256(process.workbook_path),
            "global_map_sha256": _sha256(global_map),
            "offline_map": True,
            "mode": mode.value,
        }
        db.commit()
        return run, True
    except Exception as exc:
        db.rollback()
        failed = db.get(GenerationRun, run.id)
        if failed:
            failed.status = GenerationStatus.failed
            failed.completed_at = _utcnow()
            failed.error_message = str(exc)[:10000]
            db.commit()
        if isinstance(exc, GeneratorIntegrationError):
            raise
        raise GeneratorIntegrationError(str(exc)) from exc


def import_existing_output(
    db: Session,
    *,
    workbook_path: Path,
    actor_user_id: str | None,
    source_label: str = "import_existing_output",
    settings: Settings | None = None,
) -> GenerationRun:
    settings = settings or get_settings()
    workbook_path = workbook_path.expanduser().resolve()
    if not workbook_path.is_file():
        raise GeneratorConfigurationError(f"Workbook non trovato: {workbook_path}")
    _assert_bootstrap_reset_allowed(db)
    fingerprint = _sha256(workbook_path)
    run = GenerationRun(
        status=GenerationStatus.running,
        mode=GenerationMode.bootstrap_reset,
        source_path=source_label,
        source_fingerprint=fingerprint,
        started_at=_utcnow(),
        created_by_user_id=actor_user_id,
    )
    db.add(run)
    db.commit()
    output_dir = (tenant_data_root_for_session(db) / "generator_runs" / f"{run.started_at:%Y%m%dT%H%M%SZ}_{run.id}").resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    copied = output_dir / "Territori_generati.xlsx"
    shutil.copy2(workbook_path, copied)
    try:
        territories = parse_generated_workbook(copied)
        global_map, documents = _prepare_runtime_documents(territories, output_dir)
        report = _replace_catalog(db, run, territories, documents, actor_user_id)
        run.status = GenerationStatus.completed
        run.completed_at = _utcnow()
        run.generator_version = "imported-output"
        run.output_dir = str(output_dir)
        run.workbook_path = str(copied)
        run.global_map_path = str(global_map)
        run.report = {**report, "mode": GenerationMode.bootstrap_reset.value, "offline_map": True}
        db.commit()
        return run
    except Exception as exc:
        db.rollback()
        failed = db.get(GenerationRun, run.id)
        if failed:
            failed.status = GenerationStatus.failed
            failed.completed_at = _utcnow()
            failed.error_message = str(exc)[:10000]
            db.commit()
        if isinstance(exc, GeneratorIntegrationError):
            raise
        raise GeneratorIntegrationError(str(exc)) from exc
