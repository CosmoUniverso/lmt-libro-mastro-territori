from __future__ import annotations

from app.tenancy import current_tenant_data_root, tenant_data_root_for_session
import hashlib
import html
import io
import json
import math
import mimetypes
import re
import secrets
import shutil
import shlex
import subprocess
import zipfile
import threading
from collections import Counter
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath
from typing import Any, BinaryIO, Iterable

from openpyxl import load_workbook
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session, selectinload

from app.config import Settings, get_settings
from app.models import (
    Assignment,
    AssignmentStatus,
    CatalogImportMode,
    CatalogRevision,
    CatalogRevisionStatus,
    CatalogSourceType,
    CopyKind,
    Territory,
    TerritoryAddress,
    TerritoryAsset,
    TerritoryAssetKind,
    TerritoryBook,
    TerritoryCopy,
    TerritoryDocumentVersion,
    TerritoryRevision,
    TerritoryShareLink,
)
from app.services.audit import record_audit
from app.services.assignments import lock_copies
from app.services.movement_integrity import lock_territories
from app.services.territory_history import capture_territories, record_reversible_operation
from app.services.generator_integration import _address_source_key, _dominant_zone_name, _write_territory_workbook
from app.services.generator_maps import write_mesh_maps
from app.services.territory_zones import ensure_zone


class CatalogImportError(RuntimeError):
    code = "CATALOG_IMPORT_ERROR"


class CatalogValidationFailed(CatalogImportError):
    code = "CATALOG_VALIDATION_FAILED"


class CatalogStateError(CatalogImportError):
    code = "CATALOG_STATE_INVALID"


class CatalogSecurityError(CatalogImportError):
    code = "CATALOG_FILE_REJECTED"


@dataclass(frozen=True)
class ValidationIssue:
    severity: str
    code: str
    message: str
    territory: int | None = None
    sheet: str | None = None
    row: int | None = None
    field: str | None = None
    value: Any = None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        return {key: value for key, value in data.items() if value is not None}


@dataclass(frozen=True)
class StoredFile:
    path: Path
    original_name: str
    sha256: str
    size_bytes: int
    mime_type: str


_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
_MEDIA_EXTENSIONS = _IMAGE_EXTENSIONS | {".pdf", ".zip"}
_FILENAME_RE = re.compile(
    r"^territorio[\s_-]*(?P<number>\d{1,6})(?:[\s_-]*(?P<side>front|fronte|back|retro))?$",
    re.IGNORECASE,
)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _apply_manual_address_override(territory: Territory, row: dict[str, Any]) -> dict[str, Any]:
    """Reapply manual address edits after catalog publish/rollback."""
    result = dict(row)
    overrides = dict((territory.manual_overrides or {}).get("address_overrides") or {})
    override = overrides.get(str(row.get("source_key") or ""))
    if isinstance(override, dict):
        for field in ("zone", "street", "civic", "full_address", "families", "notes", "has_porter"):
            if field in override:
                result[field] = override[field]
    return result


def _catalog_source_number(territory: Territory) -> int:
    overrides = dict(territory.manual_overrides or {})
    try:
        return int(overrides.get("catalog_source_number", territory.number))
    except (TypeError, ValueError):
        return int(territory.number)


def _effective_address_rows(territory: Territory, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Apply persistent v0.13 manual add/delete/edit rules to catalog rows."""
    overrides = dict(territory.manual_overrides or {})
    deleted = {str(value) for value in (overrides.get("deleted_address_source_keys") or [])}
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for source in rows:
        source_key = str(source.get("source_key") or "")
        if not source_key or source_key in deleted:
            continue
        effective = _apply_manual_address_override(territory, source)
        result.append(effective)
        seen.add(source_key)

    manual = dict(overrides.get("manual_addresses") or {})
    for source_key, payload in manual.items():
        if source_key in deleted or source_key in seen or not isinstance(payload, dict):
            continue
        row = dict(payload)
        row["source_key"] = source_key
        row = _apply_manual_address_override(territory, row)
        result.append(row)
        seen.add(source_key)

    result.sort(key=lambda row: (int(row.get("sequence") or 10**9), str(row.get("source_key") or "")))
    for sequence, row in enumerate(result, start=1):
        row["sequence"] = sequence
    return result


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_label(value: str) -> str:
    clean = " ".join(value.split()).strip()
    if not clean:
        raise CatalogImportError("L'etichetta della revisione è obbligatoria.")
    return clean[:200]


def _revision_root(settings: Settings, revision_id: str, db: Session) -> Path:
    return (tenant_data_root_for_session(db) / "catalog_staging" / revision_id).resolve()


def create_revision(
    db: Session,
    *,
    book: TerritoryBook,
    mode: CatalogImportMode,
    label: str,
    actor_user_id: str | None,
    source_type: CatalogSourceType = CatalogSourceType.imported,
    settings: Settings | None = None,
) -> CatalogRevision:
    settings = settings or get_settings()
    current = db.scalar(
        select(CatalogRevision).where(
            CatalogRevision.book == book,
            CatalogRevision.status == CatalogRevisionStatus.published,
        )
    )
    if mode == CatalogImportMode.initial and current:
        raise CatalogStateError("Esiste già una revisione pubblicata: usare la modalità aggiornamento.")
    if mode == CatalogImportMode.update and not current:
        # Compatibilità con cataloghi 0.9.x già presenti ma non ancora revisionati.
        has_catalog = db.scalar(select(func.count()).select_from(Territory).where(Territory.book == book)) or 0
        if not has_catalog:
            raise CatalogStateError("Non esiste un catalogo da aggiornare: usare la prima importazione.")

    row = CatalogRevision(
        book=book,
        label=_safe_label(label),
        source_type=source_type,
        import_mode=mode,
        status=CatalogRevisionStatus.staging,
        parent_revision_id=current.id if current else None,
        staging_dir="pending",
        created_by_user_id=actor_user_id,
    )
    db.add(row)
    db.flush()
    root = _revision_root(settings, row.id, db)
    root.mkdir(parents=True, exist_ok=False)
    (root / "uploads").mkdir()
    (root / "media").mkdir()
    (root / "generated").mkdir()
    row.staging_dir = str(root)
    record_audit(
        db,
        actor_user_id=actor_user_id,
        action="catalog_revision.create",
        entity_type="catalog_revision",
        entity_id=row.id,
        payload={"book": book.value, "mode": mode.value, "label": row.label},
    )
    db.commit()
    return row


def _stream_to_path(source: BinaryIO, destination: Path, *, max_bytes: int) -> int:
    size = 0
    with destination.open("xb") as target:
        while True:
            chunk = source.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > max_bytes:
                target.close()
                destination.unlink(missing_ok=True)
                raise CatalogSecurityError(f"File oltre il limite di {max_bytes} byte.")
            target.write(chunk)
    return size


def _detect_type(path: Path) -> tuple[str, str]:
    with path.open("rb") as stream:
        head = stream.read(32)
    suffix = path.suffix.casefold()
    if head.startswith(b"%PDF-"):
        return "pdf", "application/pdf"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image", "image/png"
    if head[:3] == b"\xff\xd8\xff":
        return "image", "image/jpeg"
    if head.startswith(b"RIFF") and head[8:12] == b"WEBP":
        return "image", "image/webp"
    if head.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(path) as archive:
                names = set(archive.namelist())
                if "[Content_Types].xml" in names and "xl/workbook.xml" in names:
                    if any(name.casefold().endswith("vbaproject.bin") for name in names):
                        raise CatalogSecurityError("Workbook con macro VBA non consentito.")
                    return "xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        except zipfile.BadZipFile as exc:
            raise CatalogSecurityError("Archivio ZIP non valido.") from exc
        return "zip", "application/zip"
    if suffix in {".html", ".htm"}:
        sample = path.read_text(encoding="utf-8", errors="strict")[:4096].casefold()
        if "<html" in sample or "<!doctype html" in sample:
            return "html", "text/html"
    raise CatalogSecurityError("Tipo di file non riconosciuto o non consentito.")



def _scan_file(path: Path, settings: Settings) -> None:
    command = settings.catalog_antivirus_command
    if not command:
        if settings.catalog_antivirus_required:
            raise CatalogSecurityError("Scanner antivirus obbligatorio ma non configurato.")
        return
    args = [*shlex.split(command), str(path)]
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=120, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise CatalogSecurityError("Scanner antivirus non disponibile o scaduto.") from exc
    if result.returncode == 1:
        raise CatalogSecurityError(f"File rifiutato dallo scanner antivirus: {path.name}")
    if result.returncode != 0:
        raise CatalogSecurityError("Lo scanner antivirus non ha completato correttamente il controllo.")

def store_upload(
    revision: CatalogRevision,
    *,
    source: BinaryIO,
    original_name: str,
    role: str,
    settings: Settings | None = None,
) -> StoredFile:
    settings = settings or get_settings()
    limits = {
        "workbook": settings.catalog_xlsx_max_bytes,
        "map": settings.catalog_html_max_bytes,
        "media": settings.catalog_media_file_max_bytes,
    }
    if role not in limits:
        raise CatalogImportError(f"Ruolo file non valido: {role}")
    original_basename = Path(original_name).name[:500]
    safe_suffix = Path(original_basename).suffix.casefold()[:10]
    if role == "media":
        safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(original_basename).stem)[:180] or "media"
        destination_name = f"media-{secrets.token_hex(8)}--{safe_stem}{safe_suffix}"
    else:
        destination_name = f"{role}-{secrets.token_hex(12)}{safe_suffix}"
    uploads_dir = Path(revision.staging_dir) / "uploads"
    destination = uploads_dir / destination_name
    current_size = sum(path.stat().st_size for path in uploads_dir.iterdir() if path.is_file())
    remaining = settings.catalog_session_max_bytes - current_size
    if remaining <= 0:
        raise CatalogSecurityError("La sessione di importazione ha raggiunto il limite totale configurato.")
    size = _stream_to_path(source, destination, max_bytes=min(limits[role], remaining))
    detected, mime = _detect_type(destination)
    _scan_file(destination, settings)
    expected = {"workbook": {"xlsx"}, "map": {"html"}, "media": {"image", "pdf", "zip"}}[role]
    if role == "media" and detected in {"image", "pdf"} and size > settings.catalog_single_media_max_bytes:
        destination.unlink(missing_ok=True)
        raise CatalogSecurityError(f"File multimediale oltre il limite di {settings.catalog_single_media_max_bytes} byte.")
    if detected not in expected:
        destination.unlink(missing_ok=True)
        raise CatalogSecurityError(f"Il file {original_name!r} non è valido per il campo {role}.")
    stored = StoredFile(destination, original_basename, sha256_file(destination), size, mime)
    if role == "workbook":
        revision.workbook_path = str(destination)
        revision.workbook_sha256 = stored.sha256
    elif role == "map":
        revision.source_map_path = str(destination)
        revision.map_sha256 = stored.sha256
    else:
        # Il campo conserva l'ultimo archivio; i file singoli restano nella cartella uploads.
        if detected == "zip":
            revision.media_archive_path = str(destination)
            revision.media_archive_sha256 = stored.sha256
    return stored


def _zip_entries_safe(archive: zipfile.ZipFile, settings: Settings) -> list[zipfile.ZipInfo]:
    entries = archive.infolist()
    if len(entries) > settings.catalog_max_files:
        raise CatalogSecurityError("L'archivio contiene troppi file.")
    total = 0
    valid: list[zipfile.ZipInfo] = []
    for info in entries:
        if info.is_dir():
            continue
        path = PurePosixPath(info.filename)
        unix_mode = (info.external_attr >> 16) & 0o170000
        if unix_mode == 0o120000:
            raise CatalogSecurityError("Collegamento simbolico non consentito nello ZIP.")
        if path.is_absolute() or ".." in path.parts or len(path.parts) > 8:
            raise CatalogSecurityError("Percorso non sicuro nell'archivio ZIP.")
        total += info.file_size
        if total > settings.catalog_zip_extracted_max_bytes:
            raise CatalogSecurityError("Contenuto ZIP estratto oltre il limite configurato.")
        if info.compress_size and info.file_size / info.compress_size > 200:
            raise CatalogSecurityError("Rapporto di compressione ZIP sospetto.")
        if Path(info.filename).suffix.casefold() not in (_IMAGE_EXTENSIONS | {".pdf"}):
            raise CatalogSecurityError(f"Estensione non consentita nello ZIP: {info.filename}")
        valid.append(info)
    return valid


def _normalize_image(source: Path, destination: Path) -> tuple[str, int]:
    try:
        with Image.open(source) as image:
            image.load()
            image = ImageOps.exif_transpose(image)
            if image.width * image.height > 50_000_000:
                raise CatalogSecurityError("Immagine con numero di pixel eccessivo.")
            if image.mode not in {"RGB", "RGBA"}:
                image = image.convert("RGB")
            destination = destination.with_suffix(".webp")
            image.save(destination, format="WEBP", quality=90, method=6, exif=b"")
    except (UnidentifiedImageError, OSError) as exc:
        raise CatalogSecurityError(f"Immagine non valida: {source.name}") from exc
    return str(destination), destination.stat().st_size


def _pdf_is_safe(path: Path) -> None:
    data = path.read_bytes()
    if len(data) < 8 or not data.startswith(b"%PDF-") or b"%%EOF" not in data[-4096:]:
        raise CatalogSecurityError(f"PDF non valido: {path.name}")
    forbidden = (b"/JavaScript", b"/JS", b"/Launch", b"/EmbeddedFile", b"/RichMedia")
    if any(token in data for token in forbidden):
        raise CatalogSecurityError(f"PDF con contenuto attivo non consentito: {path.name}")


def _media_identity(filename: str) -> tuple[int, TerritoryAssetKind] | None:
    path = Path(filename)
    match = _FILENAME_RE.fullmatch(path.stem)
    if not match:
        return None
    number = int(match.group("number"))
    side = (match.group("side") or "front").casefold()
    if path.suffix.casefold() == ".pdf":
        return number, TerritoryAssetKind.pdf
    kind = TerritoryAssetKind.image_back if side in {"back", "retro"} else TerritoryAssetKind.image_front
    return number, kind


def collect_media(revision: CatalogRevision, settings: Settings | None = None) -> tuple[dict[tuple[int, TerritoryAssetKind], StoredFile], list[ValidationIssue]]:
    settings = settings or get_settings()
    root = Path(revision.staging_dir)
    candidates: list[tuple[str, Path]] = []
    issues: list[ValidationIssue] = []
    for path in (root / "uploads").iterdir():
        detected, _ = _detect_type(path)
        if detected in {"image", "pdf"}:
            original_name = path.name.split("--", 1)[1] if "--" in path.name else path.name
            candidates.append((original_name, path))
        elif detected == "zip":
            with zipfile.ZipFile(path) as archive:
                for info in _zip_entries_safe(archive, settings):
                    destination = root / "media" / f"zip-{secrets.token_hex(10)}{Path(info.filename).suffix.casefold()}"
                    with archive.open(info) as source, destination.open("xb") as target:
                        shutil.copyfileobj(source, target, length=1024 * 1024)
                    _scan_file(destination, settings)
                    candidates.append((Path(info.filename).name, destination))

    if len(candidates) > settings.catalog_max_files:
        raise CatalogSecurityError("La sessione contiene troppi file multimediali.")

    result: dict[tuple[int, TerritoryAssetKind], StoredFile] = {}
    processed_dir = root / "generated" / "media"
    processed_dir.mkdir(parents=True, exist_ok=True)
    for original_name, path in candidates:
        identity = _media_identity(original_name)
        if not identity:
            issues.append(ValidationIssue("warning", "media_name_unrecognized", "Nome file non associabile a un territorio.", value=original_name))
            continue
        number, kind = identity
        key = (number, kind)
        if key in result:
            issues.append(ValidationIssue("error", "duplicate_media_side", "Più file per lo stesso lato del territorio.", territory=number, value=original_name))
            continue
        detected, mime = _detect_type(path)
        if detected == "image":
            dest = processed_dir / f"territorio_{number:03d}_{'back' if kind == TerritoryAssetKind.image_back else 'front'}"
            normalized_path, size = _normalize_image(path, dest)
            normalized = Path(normalized_path)
            result[key] = StoredFile(normalized, original_name, sha256_file(normalized), size, "image/webp")
        elif detected == "pdf":
            _pdf_is_safe(path)
            dest = processed_dir / f"territorio_{number:03d}.pdf"
            shutil.copy2(path, dest)
            result[(number, TerritoryAssetKind.pdf)] = StoredFile(dest, original_name, sha256_file(dest), dest.stat().st_size, "application/pdf")
    return result, issues


def _clean(value: Any) -> Any:
    return value.strip() if isinstance(value, str) else value


def _read_rows(ws) -> tuple[list[str], list[tuple[int, dict[str, Any]]]]:
    iterator = ws.iter_rows(values_only=True)
    try:
        header_values = next(iterator)
    except StopIteration:
        return [], []
    headers = [str(value).strip() if value is not None else "" for value in header_values]
    rows: list[tuple[int, dict[str, Any]]] = []
    for row_number, values in enumerate(iterator, start=2):
        if not any(value is not None for value in values):
            continue
        rows.append((row_number, {header: _clean(value) for header, value in zip(headers, values) if header}))
    return headers, rows


def _sheet_number(name: str) -> int | None:
    match = re.fullmatch(r"Territorio\s+(\d+)", name, flags=re.IGNORECASE)
    return int(match.group(1)) if match else None


def _int_field(value: Any, *, allow_zero: bool = True) -> int:
    if value is None or value == "":
        raise ValueError("missing")
    if isinstance(value, bool):
        raise ValueError("boolean")
    number = int(value)
    if number < 0 or (number == 0 and not allow_zero):
        raise ValueError("range")
    return number


def _float_field(value: Any, *, minimum: float, maximum: float) -> float:
    if value is None or value == "":
        raise ValueError("missing")
    number = float(value)
    if not math.isfinite(number) or not minimum <= number <= maximum:
        raise ValueError("range")
    return number


def validate_workbook(path: Path, *, expected_book: TerritoryBook) -> tuple[list[dict[str, Any]], list[ValidationIssue]]:
    issues: list[ValidationIssue] = []
    try:
        workbook = load_workbook(path, read_only=True, data_only=True)
    except Exception as exc:
        raise CatalogSecurityError("Workbook XLSX non leggibile.") from exc
    try:
        if "Riepilogo" not in workbook.sheetnames:
            return [], [ValidationIssue("error", "summary_missing", "Foglio Riepilogo mancante.")]
        _, summary_rows = _read_rows(workbook["Riepilogo"])
        summaries: dict[int, tuple[int, dict[str, Any]]] = {}
        for row_number, row in summary_rows:
            value = row.get("Territorio")
            if value is None:
                continue
            try:
                number = _int_field(value, allow_zero=False)
            except (TypeError, ValueError):
                issues.append(ValidationIssue("error", "territory_number_invalid", "Numero territorio non valido.", sheet="Riepilogo", row=row_number, field="Territorio", value=value))
                continue
            if number in summaries:
                issues.append(ValidationIssue("error", "territory_duplicate", "Numero territorio duplicato nel riepilogo.", territory=number, sheet="Riepilogo", row=row_number))
            summaries[number] = (row_number, row)
            explicit = " ".join(str(row.get(name) or "") for name in ("Libro", "Tipo", "Categoria", "Tag", "Tags")).casefold()
            if explicit and (("commercial" in explicit) != (expected_book == TerritoryBook.commercial)):
                issues.append(ValidationIssue("error", "book_mismatch", "Il territorio appartiene a un libro diverso dalla sessione.", territory=number, sheet="Riepilogo", row=row_number, value=explicit))

        sheets = {number: name for name in workbook.sheetnames if (number := _sheet_number(name)) is not None}
        for number in summaries:
            if number not in sheets:
                issues.append(ValidationIssue("error", "territory_sheet_missing", "Foglio territorio mancante.", territory=number, sheet="Riepilogo"))
        for number, sheet_name in sheets.items():
            if number not in summaries:
                issues.append(ValidationIssue("error", "summary_row_missing", "Foglio territorio non dichiarato nel riepilogo.", territory=number, sheet=sheet_name))

        territories: list[dict[str, Any]] = []
        seen_global: dict[str, int] = {}
        required = {"Ordine", "Indirizzo completo", "N. famiglie", "lat", "lon"}
        for number in sorted(set(summaries) & set(sheets)):
            sheet_name = sheets[number]
            headers, rows = _read_rows(workbook[sheet_name])
            missing_headers = required - set(headers)
            if missing_headers:
                issues.append(ValidationIssue("error", "required_columns_missing", "Colonne obbligatorie mancanti.", territory=number, sheet=sheet_name, value=sorted(missing_headers)))
                continue
            addresses: list[dict[str, Any]] = []
            seen_sequences: set[int] = set()
            seen_local: set[str] = set()
            for row_number, source in rows:
                try:
                    sequence = _int_field(source.get("Ordine"), allow_zero=False)
                except (TypeError, ValueError):
                    issues.append(ValidationIssue("error", "sequence_invalid", "Ordine non valido.", territory=number, sheet=sheet_name, row=row_number, field="Ordine", value=source.get("Ordine")))
                    continue
                if sequence in seen_sequences:
                    issues.append(ValidationIssue("error", "sequence_duplicate", "Ordine duplicato nel territorio.", territory=number, sheet=sheet_name, row=row_number, value=sequence))
                seen_sequences.add(sequence)
                full_address = " ".join(str(source.get("Indirizzo completo") or "").split())
                if not full_address:
                    issues.append(ValidationIssue("error", "address_missing", "Indirizzo completo mancante.", territory=number, sheet=sheet_name, row=row_number))
                    continue
                try:
                    families = _int_field(source.get("N. famiglie"))
                except (TypeError, ValueError):
                    issues.append(ValidationIssue("error", "families_invalid", "Famiglie mancanti, negative o non numeriche.", territory=number, sheet=sheet_name, row=row_number, field="N. famiglie", value=source.get("N. famiglie")))
                    continue
                if families == 0:
                    issues.append(ValidationIssue("warning", "families_zero", "Il civico ha zero famiglie.", territory=number, sheet=sheet_name, row=row_number))
                try:
                    latitude = _float_field(source.get("lat"), minimum=-90, maximum=90)
                    longitude = _float_field(source.get("lon"), minimum=-180, maximum=180)
                except (TypeError, ValueError):
                    issues.append(ValidationIssue("error", "coordinates_invalid", "Coordinate mancanti o non valide.", territory=number, sheet=sheet_name, row=row_number, value={"lat": source.get("lat"), "lon": source.get("lon")}))
                    continue
                normalized = re.sub(r"\s+", " ", full_address.casefold())
                if normalized in seen_local:
                    issues.append(ValidationIssue("error", "address_duplicate_local", "Civico duplicato nello stesso territorio.", territory=number, sheet=sheet_name, row=row_number, value=full_address))
                seen_local.add(normalized)
                if normalized in seen_global and seen_global[normalized] != number:
                    issues.append(ValidationIssue("error", "address_duplicate_cross_territory", "Civico presente in più territori dello stesso libro.", territory=number, sheet=sheet_name, row=row_number, value={"address": full_address, "other_territory": seen_global[normalized]}))
                seen_global[normalized] = number
                record = {
                    "sequence": sequence,
                    "zone": source.get("Zona"),
                    "street": source.get("Via"),
                    "civic": str(source.get("Civico") or ""),
                    "full_address": full_address,
                    "families": families,
                    "has_porter": str(source.get("Portiere") or "").strip().casefold() in {"sì", "si", "yes", "true", "1"},
                    "notes": source.get("Note"),
                    "latitude": latitude,
                    "longitude": longitude,
                    "geocoding": source.get("Geocodifica"),
                }
                record["source_key"] = _address_source_key(record)
                addresses.append(record)
            summary_row_number, summary = summaries[number]
            computed_families = sum(row["families"] for row in addresses)
            try:
                declared_families = _int_field(summary.get("Famiglie"))
            except (TypeError, ValueError):
                declared_families = computed_families
                issues.append(ValidationIssue("warning", "summary_families_invalid", "Totale famiglie nel riepilogo non valido; usato il totale ricalcolato.", territory=number, sheet="Riepilogo", row=summary_row_number))
            try:
                declared_civics = _int_field(summary.get("Civici"))
            except (TypeError, ValueError):
                declared_civics = len(addresses)
                issues.append(ValidationIssue("warning", "summary_civics_invalid", "Totale civici nel riepilogo non valido; usato il totale ricalcolato.", territory=number, sheet="Riepilogo", row=summary_row_number))
            if declared_families != computed_families:
                issues.append(ValidationIssue("warning", "family_total_mismatch", "Totale famiglie dichiarato diverso dal ricalcolo.", territory=number, sheet="Riepilogo", row=summary_row_number, value={"declared": declared_families, "computed": computed_families}))
            if declared_civics != len(addresses):
                issues.append(ValidationIssue("warning", "civic_total_mismatch", "Totale civici dichiarato diverso dal ricalcolo.", territory=number, sheet="Riepilogo", row=summary_row_number, value={"declared": declared_civics, "computed": len(addresses)}))
            addresses.sort(key=lambda item: item["sequence"])
            start = addresses[0] if addresses else None
            center_lat = sum(a["latitude"] for a in addresses) / len(addresses) if addresses else None
            center_lon = sum(a["longitude"] for a in addresses) / len(addresses) if addresses else None
            explicit_type = " ".join(
                str(summary.get(name) or "")
                for name in ("Libro", "Tipo", "Categoria", "Tag", "Tags", "Stato")
            ).casefold()
            special_value = summary.get("Speciale")
            is_special = (
                "special" in explicit_type
                or (isinstance(special_value, str) and special_value.strip().casefold() in {"sì", "si", "yes", "true", "1"})
                or special_value is True
            )
            territories.append({
                "number": number,
                "book": expected_book.value,
                "title": f"Territorio {'commerciale' if expected_book == TerritoryBook.commercial else 'ordinario'} {number:03d}",
                "is_special": is_special,
                "families": computed_families,
                "address_count": len(addresses),
                "quality": summary.get("Qualità"),
                "status": summary.get("Stato"),
                "route_km": float(summary["Percorso esterno km"]) if summary.get("Percorso esterno km") is not None else None,
                "walking_diameter_km": float(summary["Diametro pedonale km"]) if summary.get("Diametro pedonale km") is not None else None,
                "addresses": addresses,
                "start_latitude": start["latitude"] if start else None,
                "start_longitude": start["longitude"] if start else None,
                "start_address": start["full_address"] if start else None,
                "map_center_latitude": center_lat,
                "map_center_longitude": center_lon,
            })
        if not territories:
            issues.append(ValidationIssue("error", "no_territories", "Nessun territorio valido trovato nel workbook."))
        return territories, issues
    finally:
        workbook.close()


def extract_topology_payload(path: Path, settings: Settings | None = None) -> dict[str, Any]:
    settings = settings or get_settings()
    text = path.read_text(encoding="utf-8", errors="strict")
    if len(text.encode("utf-8")) > settings.catalog_html_max_bytes:
        raise CatalogSecurityError("Mappa HTML oltre il limite configurato.")
    marker = re.search(r"\bconst\s+payload\s*=", text)
    if not marker:
        raise CatalogValidationFailed("La mappa HTML non contiene il payload V16 atteso.")
    start = marker.end()
    decoder = json.JSONDecoder()
    try:
        payload, _ = decoder.raw_decode(text[start:].lstrip())
    except json.JSONDecodeError as exc:
        raise CatalogValidationFailed("Payload geografico JSON non valido.") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("points"), list):
        raise CatalogValidationFailed("Payload geografico privo dell'elenco points.")
    # Non viene mai eseguito o pubblicato il codice HTML sorgente.
    return payload


def validate_topology(payload: dict[str, Any], territories: list[dict[str, Any]]) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    expected_numbers = {int(item["number"]) for item in territories}
    expected_points = {
        (int(item["number"]), round(float(address["latitude"]), 6), round(float(address["longitude"]), 6)): address["full_address"]
        for item in territories
        for address in item["addresses"]
    }
    point_numbers: set[int] = set()
    map_points: dict[tuple[int, float, float], int] = {}
    invalid_points = 0
    for index, point in enumerate(payload.get("points", [])):
        try:
            number = int(point["territory"])
            lat = float(point["lat"])
            lon = float(point["lon"])
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise ValueError
            key = (number, round(lat, 6), round(lon, 6))
            if key in map_points:
                issues.append(
                    ValidationIssue(
                        "error",
                        "map_point_duplicate",
                        "Punto geografico duplicato nella mappa.",
                        territory=number,
                        row=index + 1,
                        value={"first_row": map_points[key], "lat": lat, "lon": lon},
                    )
                )
            map_points[key] = index + 1
            point_numbers.add(number)
        except (KeyError, TypeError, ValueError):
            invalid_points += 1
            if invalid_points <= 20:
                issues.append(ValidationIssue("error", "map_point_invalid", "Punto geografico non valido.", row=index + 1))
    for number in sorted(expected_numbers - point_numbers):
        issues.append(ValidationIssue("warning", "map_territory_missing", "Territorio senza punti nella mappa sorgente.", territory=number))
    for number in sorted(point_numbers - expected_numbers):
        issues.append(ValidationIssue("error", "map_unknown_territory", "La mappa contiene un territorio assente nell'Excel.", territory=number))
    for key in sorted(set(expected_points) - set(map_points)):
        number, lat, lon = key
        issues.append(
            ValidationIssue(
                "warning",
                "map_address_missing",
                "Civico dell'Excel non trovato nella mappa sorgente.",
                territory=number,
                value={"address": expected_points[key], "lat": lat, "lon": lon},
            )
        )
    for key in sorted(set(map_points) - set(expected_points)):
        number, lat, lon = key
        if number in expected_numbers:
            issues.append(
                ValidationIssue(
                    "warning",
                    "map_point_not_in_workbook",
                    "Punto della mappa non corrispondente alle coordinate dell'Excel.",
                    territory=number,
                    row=map_points[key],
                    value={"lat": lat, "lon": lon},
                )
            )
    return issues


def _normalized_address(value: str) -> str:
    return re.sub(r"\s+", " ", value.casefold()).strip()


def _compute_diff(db: Session, revision: CatalogRevision, territories: list[dict[str, Any]]) -> dict[str, Any]:
    current = [
        row
        for row in db.scalars(
            select(Territory).options(selectinload(Territory.addresses)).where(Territory.book == revision.book)
        ).all()
        if not (row.manual_overrides or {}).get("created_manual")
    ]
    by_number = {row.number: row for row in current}
    incoming = {int(item["number"]): item for item in territories}
    added = sorted(set(incoming) - set(by_number))
    removed = sorted(set(by_number) - set(incoming))
    changed: list[dict[str, Any]] = []
    unchanged: list[int] = []
    old_address_sets = {
        number: {_normalized_address(row.full_address) for row in territory.addresses}
        for number, territory in by_number.items()
    }
    new_address_sets = {
        number: {_normalized_address(row["full_address"]) for row in item["addresses"]}
        for number, item in incoming.items()
    }
    for number in sorted(set(incoming) & set(by_number)):
        old = by_number[number]
        new = incoming[number]
        old_by_address = {_normalized_address(row.full_address): row for row in old.addresses}
        new_by_address = {_normalized_address(row["full_address"]): row for row in new["addresses"]}
        common = set(old_by_address) & set(new_by_address)
        coordinates_changed = sum(
            abs(old_by_address[key].latitude - float(new_by_address[key]["latitude"])) > 1e-7
            or abs(old_by_address[key].longitude - float(new_by_address[key]["longitude"])) > 1e-7
            for key in common
        )
        new_zone = _dominant_zone_name(new["addresses"])
        delta = {
            "number": number,
            "families": [old.family_count, new["families"]] if old.family_count != new["families"] else None,
            "title": [old.title, new.get("title")] if old.title != new.get("title") else None,
            "zone": [old.zone.name if old.zone else None, new_zone] if (old.zone.name if old.zone else None) != new_zone else None,
            "quality": [old.quality, new.get("quality")] if old.quality != new.get("quality") else None,
            "status": [old.source_status, new.get("status")] if old.source_status != new.get("status") else None,
            "addresses_added": len(set(new_by_address) - set(old_by_address)),
            "addresses_removed": len(set(old_by_address) - set(new_by_address)),
            "coordinates_changed": coordinates_changed,
        }
        if any(value for key, value in delta.items() if key != "number"):
            changed.append(delta)
        else:
            unchanged.append(number)

    probable_renumberings: list[dict[str, Any]] = []
    for old_number in removed:
        old_set = old_address_sets.get(old_number, set())
        if not old_set:
            continue
        for new_number in added:
            new_set = new_address_sets.get(new_number, set())
            union = old_set | new_set
            overlap = len(old_set & new_set) / len(union) if union else 0.0
            if overlap >= 0.7:
                probable_renumberings.append({"from": old_number, "to": new_number, "overlap": round(overlap, 4)})

    probable_splits: list[dict[str, Any]] = []
    for old_number in removed:
        old_set = old_address_sets.get(old_number, set())
        matches = []
        for new_number in added:
            new_set = new_address_sets.get(new_number, set())
            coverage = len(old_set & new_set) / len(old_set) if old_set else 0.0
            if coverage >= 0.25:
                matches.append({"number": new_number, "coverage": round(coverage, 4)})
        if len(matches) > 1 and sum(item["coverage"] for item in matches) >= 0.7:
            probable_splits.append({"from": old_number, "to": matches})

    probable_merges: list[dict[str, Any]] = []
    for new_number in added:
        new_set = new_address_sets.get(new_number, set())
        matches = []
        for old_number in removed:
            old_set = old_address_sets.get(old_number, set())
            coverage = len(old_set & new_set) / len(new_set) if new_set else 0.0
            if coverage >= 0.25:
                matches.append({"number": old_number, "coverage": round(coverage, 4)})
        if len(matches) > 1 and sum(item["coverage"] for item in matches) >= 0.7:
            probable_merges.append({"from": matches, "to": new_number})

    return {
        "added": added,
        "removed": removed,
        "changed": changed,
        "unchanged": unchanged,
        "probable_renumberings": probable_renumberings,
        "probable_splits": probable_splits,
        "probable_merges": probable_merges,
    }


def _write_validation_payload(revision: CatalogRevision, territories: list[dict[str, Any]], topology: dict[str, Any] | None, media: dict[tuple[int, TerritoryAssetKind], StoredFile]) -> None:
    root = Path(revision.staging_dir) / "generated"
    payload = {"territories": territories, "topology": topology, "media": {f"{number}:{kind.value}": asdict(file) | {"path": str(file.path)} for (number, kind), file in media.items()}}
    (root / "validated_payload.json").write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True), encoding="utf-8")


def _load_validation_payload(revision: CatalogRevision) -> tuple[list[dict[str, Any]], dict[str, Any] | None, dict[tuple[int, TerritoryAssetKind], StoredFile]]:
    path = Path(revision.staging_dir) / "generated" / "validated_payload.json"
    if not path.is_file():
        raise CatalogStateError("Payload validato mancante; ripetere la validazione.")
    payload = json.loads(path.read_text(encoding="utf-8"))
    media: dict[tuple[int, TerritoryAssetKind], StoredFile] = {}
    for key, item in payload.get("media", {}).items():
        number_text, kind_text = key.split(":", 1)
        media[(int(number_text), TerritoryAssetKind(kind_text))] = StoredFile(
            Path(item["path"]), item["original_name"], item["sha256"], int(item["size_bytes"]), item["mime_type"]
        )
    return payload["territories"], payload.get("topology"), media


def validate_revision(db: Session, revision_id: str, *, actor_user_id: str | None, require_media: bool = True, settings: Settings | None = None) -> CatalogRevision:
    settings = settings or get_settings()
    revision = db.get(CatalogRevision, revision_id)
    if not revision:
        raise CatalogStateError("Revisione non trovata.")
    if revision.status not in {CatalogRevisionStatus.staging, CatalogRevisionStatus.validated, CatalogRevisionStatus.failed}:
        raise CatalogStateError("La revisione non è validabile nello stato corrente.")
    issues: list[ValidationIssue] = []
    territories: list[dict[str, Any]] = []
    topology: dict[str, Any] | None = None
    media: dict[tuple[int, TerritoryAssetKind], StoredFile] = {}
    try:
        if not revision.workbook_path:
            issues.append(ValidationIssue("error", "workbook_missing", "Excel territori obbligatorio."))
        else:
            territories, workbook_issues = validate_workbook(Path(revision.workbook_path), expected_book=revision.book)
            issues.extend(workbook_issues)
        if not revision.source_map_path:
            issues.append(ValidationIssue("error", "map_missing", "Mappa generale HTML obbligatoria."))
        else:
            topology = extract_topology_payload(Path(revision.source_map_path), settings=settings)
            if territories:
                issues.extend(validate_topology(topology, territories))
        media, media_issues = collect_media(revision, settings=settings)
        issues.extend(media_issues)
        territory_numbers = {int(item["number"]) for item in territories}
        for number, _kind in media:
            if number not in territory_numbers:
                issues.append(ValidationIssue("error", "media_without_territory", "File multimediale senza territorio corrispondente.", territory=number))
        if require_media:
            for number in sorted(territory_numbers):
                has_primary = (number, TerritoryAssetKind.image_front) in media or (number, TerritoryAssetKind.pdf) in media
                if not has_primary and revision.import_mode == CatalogImportMode.update:
                    existing_territory = db.scalar(select(Territory).where(Territory.book == revision.book, Territory.number == number))
                    if existing_territory:
                        has_primary = bool(db.scalar(select(func.count()).select_from(TerritoryAsset).where(
                            TerritoryAsset.territory_id == existing_territory.id,
                            TerritoryAsset.is_published.is_(True),
                            TerritoryAsset.kind.in_([TerritoryAssetKind.image_front, TerritoryAssetKind.pdf]),
                        )))
                if not has_primary:
                    issues.append(ValidationIssue("error", "territory_media_missing", "Territorio senza immagine principale o PDF.", territory=number))

        diff = _compute_diff(db, revision, territories) if territories else {}
        if revision.import_mode == CatalogImportMode.update:
            for number in diff.get("removed", []):
                territory = db.scalar(select(Territory).where(Territory.book == revision.book, Territory.number == number))
                open_assignment = db.scalar(select(func.count()).select_from(Assignment).where(Assignment.territory_id == territory.id, Assignment.status == AssignmentStatus.open)) if territory else 0
                if open_assignment:
                    issues.append(ValidationIssue("error", "removed_territory_in_use", "Territorio rimosso con assegnazione aperta.", territory=number))
            for candidate in diff.get("probable_renumberings", []):
                issues.append(ValidationIssue("error", "renumbering_requires_resolution", "Probabile rinumerazione da risolvere esplicitamente.", territory=candidate["to"], value=candidate))
            for candidate in diff.get("probable_splits", []):
                issues.append(ValidationIssue("error", "split_requires_resolution", "Probabile divisione di territorio da risolvere esplicitamente.", territory=candidate["from"], value=candidate))
            for candidate in diff.get("probable_merges", []):
                issues.append(ValidationIssue("error", "merge_requires_resolution", "Probabile fusione di territori da risolvere esplicitamente.", territory=candidate["to"], value=candidate))
        blocking = [issue for issue in issues if issue.severity == "error"]
        warnings = [issue for issue in issues if issue.severity == "warning"]
        report = {
            "territories": len(territories),
            "addresses": sum(len(item["addresses"]) for item in territories),
            "families": sum(int(item["families"]) for item in territories),
            "media_associated": len(media),
            "front_images": sum(kind == TerritoryAssetKind.image_front for _, kind in media),
            "back_images": sum(kind == TerritoryAssetKind.image_back for _, kind in media),
            "pdfs": sum(kind == TerritoryAssetKind.pdf for _, kind in media),
            "blocking_errors": len(blocking),
            "warnings": len(warnings),
            "issues": [issue.to_dict() for issue in issues],
        }
        revision.territory_count = report["territories"]
        revision.address_count = report["addresses"]
        revision.family_count = report["families"]
        revision.blocking_error_count = len(blocking)
        revision.warning_count = len(warnings)
        revision.validation_report = report
        revision.diff_report = diff
        revision.validated_at = utcnow()
        revision.status = CatalogRevisionStatus.validated if not blocking else CatalogRevisionStatus.failed
        if not blocking:
            _write_validation_payload(revision, territories, topology, media)
        record_audit(db, actor_user_id=actor_user_id, action="catalog_revision.validate", entity_type="catalog_revision", entity_id=revision.id, payload={"blocking_errors": len(blocking), "warnings": len(warnings), "territories": len(territories)})
        db.commit()
        return revision
    except CatalogImportError:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise CatalogImportError(str(exc)) from exc


def _snapshot_payload(item: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in item.items() if key != "addresses"} | {"addresses": item["addresses"]}


def _next_document_version(db: Session, territory_id: str) -> int:
    current = db.scalar(select(func.max(TerritoryDocumentVersion.version)).where(TerritoryDocumentVersion.territory_id == territory_id))
    return int(current or 0) + 1


def _next_asset_version(db: Session, territory_id: str, kind: TerritoryAssetKind) -> int:
    current = db.scalar(
        select(func.max(TerritoryAsset.version)).where(
            TerritoryAsset.territory_id == territory_id, TerritoryAsset.kind == kind
        )
    )
    return int(current or 0) + 1


_PUBLISH_LOCKS = {book: threading.Lock() for book in TerritoryBook}


def _write_catalog_backup(
    revision: CatalogRevision,
    territories: list[Territory],
    *,
    settings: Settings,
    db: Session,
) -> Path:
    backup_root = tenant_data_root_for_session(db) / "backups"
    backup_root.mkdir(parents=True, exist_ok=True)
    timestamp = utcnow().strftime("%Y%m%dT%H%M%SZ")
    path = backup_root / f"catalog-{revision.book.value}-before-{revision.id}-{timestamp}.json"
    payload = {
        "created_at": utcnow().isoformat(),
        "target_revision_id": revision.id,
        "book": revision.book.value,
        "territories": [
            {
                "id": territory.id,
                "number": territory.number,
                "title": territory.title,
                "active": territory.is_active,
                "zone_id": territory.zone_id,
                "family_count": territory.family_count,
                "address_count": territory.address_count,
                "catalog_revision_id": territory.catalog_revision_id,
                "addresses": [
                    {
                        "source_key": address.source_key,
                        "sequence": address.sequence,
                        "zone": address.zone,
                        "street": address.street,
                        "civic": address.civic,
                        "full_address": address.full_address,
                        "families": address.families,
                        "latitude": address.latitude,
                        "longitude": address.longitude,
                    }
                    for address in territory.addresses
                ],
                "assets": [
                    {"kind": asset.kind.value, "sha256": asset.sha256, "path": asset.storage_path, "published": asset.is_published}
                    for asset in territory.assets
                ],
            }
            for territory in territories
        ],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2), encoding="utf-8")
    revision.backup_path = str(path)
    return path


def publish_revision(db: Session, revision_id: str, *, actor_user_id: str | None, confirmed: bool, settings: Settings | None = None) -> CatalogRevision:
    settings = settings or get_settings()
    if not confirmed:
        raise CatalogStateError("Conferma esplicita obbligatoria.")
    revision = db.get(CatalogRevision, revision_id)
    if not revision:
        raise CatalogStateError("Revisione non trovata.")
    if revision.status != CatalogRevisionStatus.validated or revision.blocking_error_count:
        raise CatalogValidationFailed("La revisione non è pubblicabile: validazione assente o errori bloccanti.")
    territories, _topology, media = _load_validation_payload(revision)
    staging = Path(revision.staging_dir)
    publish_root = (tenant_data_root_for_session(db) / "catalog_revisions" / revision.id).resolve()
    temp_publish = publish_root.with_name(publish_root.name + ".publishing")
    local_lock: threading.Lock | None = None
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": f"lmt-catalog-{revision.book.value}"})
    else:
        local_lock = _PUBLISH_LOCKS[revision.book]
        if not local_lock.acquire(blocking=False):
            raise CatalogStateError("È già in corso una pubblicazione per questo catalogo.")
    renamed = False

    try:
        if temp_publish.exists():
            shutil.rmtree(temp_publish)
        shutil.copytree(staging, temp_publish)
        generated_root = temp_publish / "generated" / "runtime"
        global_map, maps = write_mesh_maps(territories, generated_root)
        tables_dir = generated_root / "territori" / "tabelle"
        documents: dict[str, dict[str, Path]] = {}
        for item in territories:
            number = int(item["number"])
            book_value = str(item.get("book") or revision.book.value)
            token = f"{book_value}-{number}"
            table_path = tables_dir / f"territorio_{book_value}_{number:03d}.xlsx"
            _write_territory_workbook(item, table_path)
            documents[token] = {"map": maps[token], "table": table_path}
        current_published = db.scalar(select(CatalogRevision).where(CatalogRevision.book == revision.book, CatalogRevision.status == CatalogRevisionStatus.published))
        existing = db.scalars(
            select(Territory)
            .options(selectinload(Territory.addresses), selectinload(Territory.documents), selectinload(Territory.assets))
            .where(Territory.book == revision.book)
        ).all()
        backup_path = _write_catalog_backup(revision, existing, settings=settings, db=db)
        by_number = {
            _catalog_source_number(row): row
            for row in existing
            if not (row.manual_overrides or {}).get("created_manual")
        }
        incoming_numbers = {int(item["number"]) for item in territories}

        for old in existing:
            if _catalog_source_number(old) not in incoming_numbers and not (old.manual_overrides or {}).get("created_manual"):
                old.is_active = False

        for item in territories:
            number = int(item["number"])
            territory = by_number.get(number)
            zone = ensure_zone(db, name=_dominant_zone_name(item["addresses"]), actor_user_id=actor_user_id, audit_creation=True)
            if territory is None:
                territory = Territory(number=number, book=revision.book, zone_id=zone.id, created_at=utcnow())
                territory.copies = [TerritoryCopy(kind=CopyKind.physical), TerritoryCopy(kind=CopyKind.digital)]
                db.add(territory)
                db.flush()
            territory.zone_id = zone.id
            overrides = territory.manual_overrides or {}
            if "title" not in overrides:
                territory.title = item.get("title")
            if "is_active" not in overrides:
                territory.is_active = True
            if "is_special" not in overrides:
                territory.is_special = bool(item.get("is_special"))
            territory.catalog_revision_id = revision.id
            territory.family_count = int(item["families"])
            territory.address_count = int(item["address_count"])
            territory.quality = item.get("quality")
            territory.source_status = item.get("status")
            territory.route_km = item.get("route_km")
            territory.walking_diameter_km = item.get("walking_diameter_km")
            if territory.start_source not in {"manual"}:
                territory.start_latitude = item.get("start_latitude")
                territory.start_longitude = item.get("start_longitude")
                territory.start_address = item.get("start_address")
                territory.start_source = "first_address"
            territory.map_center_latitude = item.get("map_center_latitude")
            territory.map_center_longitude = item.get("map_center_longitude")

            db.execute(delete(TerritoryAddress).where(TerritoryAddress.territory_id == territory.id))
            effective_rows = _effective_address_rows(territory, list(item["addresses"]))
            territory.family_count = sum(int(row.get("families") or 0) for row in effective_rows)
            territory.address_count = len(effective_rows)
            for row in effective_rows:
                db.add(TerritoryAddress(
                    territory_id=territory.id,
                    generation_run_id=None,
                    catalog_revision_id=revision.id,
                    source_key=row["source_key"], sequence=row["sequence"], zone=row.get("zone"), street=row.get("street"), civic=row.get("civic"),
                    full_address=row["full_address"], families=row["families"], has_porter=row["has_porter"], notes=row.get("notes"),
                    latitude=row["latitude"], longitude=row["longitude"], geocoding=row.get("geocoding"),
                ))
            db.add(TerritoryRevision(
                catalog_revision_id=revision.id, territory_id=territory.id, book=revision.book, number=number,
                title=territory.title, zone_name=zone.name, family_count=territory.family_count or 0, address_count=territory.address_count or 0,
                quality=territory.quality, source_status=territory.source_status, route_km=territory.route_km,
                walking_diameter_km=territory.walking_diameter_km, start_latitude=territory.start_latitude,
                start_longitude=territory.start_longitude, start_address=territory.start_address, snapshot=_snapshot_payload(item),
            ))
            doc_paths = documents[f"{revision.book.value}-{number}"]
            version = _next_document_version(db, territory.id)
            for previous in territory.documents:
                previous.is_published = False
            document = TerritoryDocumentVersion(
                territory_id=territory.id, version=version,
                map_path=str(doc_paths["map"]), table_path=str(doc_paths["table"]),
                sha256=sha256_file(doc_paths["map"]), is_published=True,
                catalog_revision_id=revision.id, created_by_user_id=actor_user_id,
            )
            db.add(document)
            for (asset_number, kind), stored in media.items():
                if asset_number != number:
                    continue
                for previous_asset in db.scalars(select(TerritoryAsset).where(
                    TerritoryAsset.territory_id == territory.id,
                    TerritoryAsset.kind == kind,
                    TerritoryAsset.is_published.is_(True),
                )).all():
                    previous_asset.is_published = False
                source_path = temp_publish / stored.path.relative_to(staging)
                db.add(TerritoryAsset(
                    catalog_revision_id=revision.id, territory_id=territory.id, territory_number=number, kind=kind, version=1,
                    original_name=stored.original_name, storage_path=str(source_path), mime_type=stored.mime_type,
                    size_bytes=stored.size_bytes, sha256=stored.sha256, is_published=True, created_by_user_id=actor_user_id,
                ))
            # Tabelle e mappe generate sono asset espliciti.
            for kind, path, mime in (
                (TerritoryAssetKind.map, doc_paths["map"], "text/html"),
                (TerritoryAssetKind.table, doc_paths["table"], "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
            ):
                for previous_asset in db.scalars(select(TerritoryAsset).where(
                    TerritoryAsset.territory_id == territory.id,
                    TerritoryAsset.kind == kind,
                    TerritoryAsset.is_published.is_(True),
                )).all():
                    previous_asset.is_published = False
                db.add(TerritoryAsset(catalog_revision_id=revision.id, territory_id=territory.id, territory_number=number, kind=kind, version=1, original_name=path.name, storage_path=str(path), mime_type=mime, size_bytes=path.stat().st_size, sha256=sha256_file(path), is_published=True, created_by_user_id=actor_user_id))

        if current_published and current_published.id != revision.id:
            current_published.status = CatalogRevisionStatus.superseded
            # La revisione pubblicata è protetta da un indice univoco parziale.
            # Forziamo l'UPDATE prima di promuovere la nuova revisione, altrimenti
            # SQLite/PostgreSQL possono tentare l'INSERT/UPDATE nel verso opposto.
            db.flush()
        revision.status = CatalogRevisionStatus.published
        revision.published_at = utcnow()
        revision.published_by_user_id = actor_user_id
        revision.global_map_path = str(global_map)
        revision.published_dir = str(publish_root)
        record_audit(db, actor_user_id=actor_user_id, action="catalog_revision.publish", entity_type="catalog_revision", entity_id=revision.id, payload={"book": revision.book.value, "territories": revision.territory_count, "addresses": revision.address_count, "families": revision.family_count, "diff": revision.diff_report, "backup_path": str(backup_path)})
        db.flush()
        if publish_root.exists():
            raise CatalogStateError("Directory definitiva della revisione già esistente.")
        temp_publish.rename(publish_root)
        renamed = True
        # Aggiorna i percorsi dal suffisso temporaneo a quello definitivo.
        old_prefix = str(temp_publish)
        new_prefix = str(publish_root)
        revision.global_map_path = revision.global_map_path.replace(old_prefix, new_prefix, 1)
        for asset in db.scalars(select(TerritoryAsset).where(TerritoryAsset.catalog_revision_id == revision.id)).all():
            asset.storage_path = asset.storage_path.replace(old_prefix, new_prefix, 1)
        for doc in db.scalars(select(TerritoryDocumentVersion).where(TerritoryDocumentVersion.catalog_revision_id == revision.id)).all():
            if doc.map_path:
                doc.map_path = doc.map_path.replace(old_prefix, new_prefix, 1)
            if doc.table_path:
                doc.table_path = doc.table_path.replace(old_prefix, new_prefix, 1)
        db.commit()
        return revision
    except Exception:
        db.rollback()
        if temp_publish.exists():
            shutil.rmtree(temp_publish, ignore_errors=True)
        if renamed and publish_root.exists():
            shutil.rmtree(publish_root, ignore_errors=True)
        raise
    finally:
        if local_lock is not None and local_lock.locked():
            local_lock.release()


def active_revision(db: Session, book: TerritoryBook) -> CatalogRevision | None:
    return db.scalar(select(CatalogRevision).where(CatalogRevision.book == book, CatalogRevision.status == CatalogRevisionStatus.published))



def create_manual_territory(
    db: Session,
    *,
    book: TerritoryBook,
    number: int,
    zone_name: str,
    title: str | None,
    notes: str | None,
    actor_user_id: str | None,
    is_special: bool = True,
) -> Territory:
    if number < 1:
        raise ValueError("Il numero territorio deve essere positivo.")
    if db.scalar(select(Territory).where(Territory.book == book, Territory.number == number)):
        raise ValueError("Esiste già un territorio con questo numero nel libro selezionato.")
    zone = ensure_zone(db, name=zone_name, actor_user_id=actor_user_id, audit_creation=True)
    revision = active_revision(db, book)
    territory = Territory(
        number=number,
        book=book,
        zone_id=zone.id,
        title=(" ".join(title.split())[:200] if title else f"Territorio speciale {number:03d}"),
        notes=(notes.strip() if notes else None),
        is_active=True,
        is_special=is_special,
        catalog_revision_id=revision.id if revision else None,
        manual_overrides={
            "created_manual": True,
            "title": True,
            "is_active": True,
            "is_special": True,
        },
        created_at=utcnow(),
    )
    territory.copies = [TerritoryCopy(kind=CopyKind.physical), TerritoryCopy(kind=CopyKind.digital)]
    db.add(territory)
    db.flush()
    record_audit(
        db,
        actor_user_id=actor_user_id,
        action="territory.manual_create",
        entity_type="territory",
        entity_id=territory.id,
        payload={"book": book.value, "number": number, "is_special": is_special, "zone": zone.name},
    )
    db.commit()
    return territory


def update_territory_metadata(
    db: Session,
    territory_id: str,
    *,
    actor_user_id: str | None,
    title: str | None = None,
    notes: str | None = None,
    is_active: bool | None = None,
    is_special: bool | None = None,
    clear_title_override: bool = False,
    clear_active_override: bool = False,
    clear_special_override: bool = False,
    commit: bool = True,
) -> Territory:
    territory = db.get(Territory, territory_id)
    if not territory:
        raise ValueError("Territorio non trovato.")
    before_history = capture_territories(db, [territory.id], include_addresses=True)
    before = {
        "title": territory.title,
        "notes": territory.notes,
        "is_active": territory.is_active,
        "is_special": territory.is_special,
        "manual_overrides": territory.manual_overrides or {},
    }
    overrides = dict(territory.manual_overrides or {})
    if clear_title_override:
        overrides.pop("title", None)
    elif title is not None:
        clean = " ".join(title.split())
        if not clean:
            raise ValueError("Il titolo non può essere vuoto.")
        territory.title = clean[:200]
        overrides["title"] = True
    if notes is not None:
        territory.notes = notes.strip() or None
    if clear_active_override:
        overrides.pop("is_active", None)
    elif is_active is not None:
        if not is_active:
            lock_territories(db, [territory.id])
            copy_ids = [copy.id for copy in territory.copies]
            if copy_ids:
                lock_copies(db, copy_ids)
            open_count = db.scalar(
                select(func.count()).select_from(Assignment).where(
                    Assignment.territory_id == territory.id,
                    Assignment.status == AssignmentStatus.open,
                )
            ) or 0
            if open_count:
                raise ValueError("Il territorio è fuori. Registra il rientro prima di archiviarlo.")
        territory.is_active = is_active
        overrides["is_active"] = True
    if clear_special_override:
        overrides.pop("is_special", None)
    elif is_special is not None:
        territory.is_special = is_special
        overrides["is_special"] = True
    territory.manual_overrides = overrides
    after = {
        "title": territory.title,
        "notes": territory.notes,
        "is_active": territory.is_active,
        "is_special": territory.is_special,
        "manual_overrides": overrides,
    }
    record_audit(
        db,
        actor_user_id=actor_user_id,
        action="territory.metadata.update",
        entity_type="territory",
        entity_id=territory.id,
        payload={"before": before, "after": after},
    )
    after_history = capture_territories(db, [territory.id], include_addresses=True)
    record_reversible_operation(
        db, root_territory_id=territory.id, label="Modifica dati territorio",
        before=before_history, after=after_history, actor_user_id=actor_user_id,
    )
    if commit:
        db.commit()
    return territory


def update_territory_navigation(
    db: Session,
    territory_id: str,
    *,
    latitude: float,
    longitude: float,
    address: str | None,
    actor_user_id: str | None,
) -> Territory:
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise ValueError("Coordinate non valide.")
    territory = db.get(Territory, territory_id)
    if not territory:
        raise ValueError("Territorio non trovato.")
    before_history = capture_territories(db, [territory.id], include_addresses=True)
    before = {
        "latitude": territory.start_latitude,
        "longitude": territory.start_longitude,
        "address": territory.start_address,
        "source": territory.start_source,
    }
    territory.start_latitude = latitude
    territory.start_longitude = longitude
    territory.start_address = address.strip() if address and address.strip() else None
    territory.start_source = "manual"
    record_audit(
        db, actor_user_id=actor_user_id, action="territory.navigation.update",
        entity_type="territory", entity_id=territory.id,
        payload={
            "before": before,
            "after": {
                "latitude": latitude, "longitude": longitude,
                "address": territory.start_address, "source": "manual",
            },
        },
    )
    after_history = capture_territories(db, [territory.id], include_addresses=True)
    record_reversible_operation(
        db, root_territory_id=territory.id, label="Modifica punto di partenza",
        before=before_history, after=after_history, actor_user_id=actor_user_id,
    )
    db.commit()
    return territory


def replace_territory_asset(
    db: Session,
    territory_id: str,
    *,
    kind: TerritoryAssetKind,
    source: BinaryIO,
    original_name: str,
    actor_user_id: str | None,
    download_allowed: bool = True,
    settings: Settings | None = None,
) -> TerritoryAsset:
    settings = settings or get_settings()
    if kind not in {
        TerritoryAssetKind.image_front,
        TerritoryAssetKind.image_back,
        TerritoryAssetKind.pdf,
        TerritoryAssetKind.table,
    }:
        raise ValueError("Tipo di asset non modificabile manualmente.")
    territory = db.get(Territory, territory_id)
    if not territory:
        raise ValueError("Territorio non trovato.")
    revision = active_revision(db, territory.book)
    if not revision:
        raise CatalogStateError("Pubblicare prima una revisione del catalogo.")

    staging_root = tenant_data_root_for_session(db) / "catalog_staging" / "manual-assets"
    staging_root.mkdir(parents=True, exist_ok=True)
    suffix = Path(Path(original_name).name).suffix.casefold()[:10]
    uploaded = staging_root / f"upload-{secrets.token_hex(12)}{suffix}"
    final_candidate: Path | None = None
    try:
        maximum = settings.catalog_xlsx_max_bytes if kind == TerritoryAssetKind.table else settings.catalog_single_media_max_bytes
        size = _stream_to_path(source, uploaded, max_bytes=maximum)
        detected, mime = _detect_type(uploaded)
        expected = {
            TerritoryAssetKind.image_front: "image",
            TerritoryAssetKind.image_back: "image",
            TerritoryAssetKind.pdf: "pdf",
            TerritoryAssetKind.table: "xlsx",
        }[kind]
        if detected != expected:
            raise CatalogSecurityError("Il contenuto del file non corrisponde al tipo di asset selezionato.")
        _scan_file(uploaded, settings)
        version = _next_asset_version(db, territory.id, kind)
        destination_root = (
            tenant_data_root_for_session(db) / "catalog_revisions" / revision.id / "manual-assets" / territory.id
        ).resolve()
        destination_root.mkdir(parents=True, exist_ok=True)
        if detected == "image":
            candidate = destination_root / f"{kind.value}-v{version}-{secrets.token_hex(6)}"
            normalized_path, size = _normalize_image(uploaded, candidate)
            final_candidate = Path(normalized_path)
            mime = "image/webp"
        elif detected == "pdf":
            _pdf_is_safe(uploaded)
            final_candidate = destination_root / f"{kind.value}-v{version}-{secrets.token_hex(6)}.pdf"
            shutil.copy2(uploaded, final_candidate)
            size = final_candidate.stat().st_size
            mime = "application/pdf"
        else:
            # _detect_type ha già escluso macro e contenuti non XLSX; apriamo il file per
            # verificare che la struttura OOXML sia realmente leggibile.
            workbook = load_workbook(uploaded, read_only=True, data_only=True)
            workbook.close()
            final_candidate = destination_root / f"{kind.value}-v{version}-{secrets.token_hex(6)}.xlsx"
            shutil.copy2(uploaded, final_candidate)
            size = final_candidate.stat().st_size
            mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

        previous_assets = db.scalars(
            select(TerritoryAsset).where(
                TerritoryAsset.territory_id == territory.id,
                TerritoryAsset.kind == kind,
                TerritoryAsset.is_published.is_(True),
            )
        ).all()
        for previous in previous_assets:
            previous.is_published = False
        asset = TerritoryAsset(
            catalog_revision_id=revision.id,
            territory_id=territory.id,
            territory_number=territory.number,
            kind=kind,
            version=version,
            original_name=Path(original_name).name[:500],
            storage_path=str(final_candidate),
            mime_type=mime,
            size_bytes=size,
            sha256=sha256_file(final_candidate),
            is_published=True,
            download_allowed=download_allowed,
            created_by_user_id=actor_user_id,
        )
        db.add(asset)
        if kind == TerritoryAssetKind.table:
            document = db.scalar(
                select(TerritoryDocumentVersion)
                .where(TerritoryDocumentVersion.territory_id == territory.id)
                .order_by(TerritoryDocumentVersion.version.desc())
            )
            if document:
                document.table_path = str(final_candidate)
        record_audit(
            db,
            actor_user_id=actor_user_id,
            action="territory.asset.replace",
            entity_type="territory_asset",
            entity_id=asset.id,
            payload={
                "territory_id": territory.id,
                "kind": kind.value,
                "version": version,
                "sha256": asset.sha256,
                "previous_asset_ids": [row.id for row in previous_assets],
            },
        )
        db.commit()
        return asset
    except Exception:
        db.rollback()
        if final_candidate and final_candidate.exists():
            final_candidate.unlink(missing_ok=True)
        raise
    finally:
        uploaded.unlink(missing_ok=True)


def create_share_link(
    db: Session,
    *,
    territory_id: str,
    actor_user_id: str | None,
    duration_hours: int = 24,
    content_mode: str = "image",
    download_allowed: bool = True,
    include_addresses: bool = False,
    max_accesses: int | None = None,
) -> tuple[TerritoryShareLink, str]:
    # Evita esposizione anonima di schede e cartine in esercizio, salvo decisione esplicita.
    settings = get_settings()
    if settings.environment.casefold() in {"pilot", "production"} and not settings.public_share_links_enabled:
        raise CatalogSecurityError("Link pubblici disabilitati: richiedono autorizzazione esplicita")
    if duration_hours < 1 or duration_hours > 24 * 30:
        raise ValueError("Durata link compresa tra 1 ora e 30 giorni.")
    if content_mode not in {"image", "pdf", "link"}:
        raise ValueError("Modalità condivisione non valida.")
    territory = db.get(Territory, territory_id)
    if not territory or not territory.is_active:
        raise ValueError("Territorio non trovato.")
    token = secrets.token_urlsafe(32)
    row = TerritoryShareLink(
        territory_id=territory.id,
        token_hash=hashlib.sha256(token.encode()).hexdigest(),
        token_prefix=token[:12], content_mode=content_mode,
        expires_at=utcnow() + timedelta(hours=duration_hours), max_accesses=max_accesses,
        download_allowed=download_allowed, include_addresses=include_addresses,
        created_by_user_id=actor_user_id,
    )
    db.add(row)
    record_audit(db, actor_user_id=actor_user_id, action="territory.share_link.create", entity_type="territory_share_link", entity_id=row.id, payload={"territory_id": territory.id, "expires_at": row.expires_at.isoformat(), "content_mode": content_mode, "download_allowed": download_allowed, "include_addresses": include_addresses})
    db.commit()
    return row, token


def resolve_share_link(db: Session, token: str, *, increment: bool = True) -> TerritoryShareLink | None:
    settings = get_settings()
    if settings.environment.casefold() in {"pilot", "production"} and not settings.public_share_links_enabled:
        return None
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    row = db.scalar(select(TerritoryShareLink).options(selectinload(TerritoryShareLink.territory).selectinload(Territory.assets)).where(TerritoryShareLink.token_hash == token_hash))
    if not row or row.revoked_at:
        return None
    expires_at = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= utcnow():
        return None
    if row.max_accesses is not None and row.access_count >= row.max_accesses:
        return None
    if increment:
        row.access_count += 1
        db.commit()
    return row


def cancel_revision(db: Session, revision_id: str, *, actor_user_id: str | None) -> CatalogRevision:
    revision = db.get(CatalogRevision, revision_id)
    if not revision:
        raise CatalogStateError("Revisione non trovata.")
    if revision.status not in {
        CatalogRevisionStatus.staging,
        CatalogRevisionStatus.validated,
        CatalogRevisionStatus.failed,
    }:
        raise CatalogStateError("La revisione non può essere annullata nello stato corrente.")
    revision.status = CatalogRevisionStatus.canceled
    record_audit(
        db,
        actor_user_id=actor_user_id,
        action="catalog_revision.cancel",
        entity_type="catalog_revision",
        entity_id=revision.id,
        payload={"book": revision.book.value},
    )
    db.commit()
    staging = Path(revision.staging_dir)
    if staging.exists():
        shutil.rmtree(staging, ignore_errors=True)
    return revision


def rollback_revision(
    db: Session,
    revision_id: str,
    *,
    actor_user_id: str | None,
    confirmed: bool,
) -> CatalogRevision:
    if not confirmed:
        raise CatalogStateError("Conferma esplicita obbligatoria.")
    target = db.scalar(
        select(CatalogRevision)
        .options(selectinload(CatalogRevision.territory_snapshots))
        .where(CatalogRevision.id == revision_id)
    )
    if not target:
        raise CatalogStateError("Revisione non trovata.")
    if target.status not in {CatalogRevisionStatus.superseded, CatalogRevisionStatus.rolled_back}:
        raise CatalogStateError("È possibile ripristinare soltanto una revisione storica pubblicata.")
    current = active_revision(db, target.book)
    if not current:
        raise CatalogStateError("Nessuna revisione attiva da sostituire.")
    if current.id == target.id:
        return target

    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": f"lmt-catalog-{target.book.value}"})

    existing = db.scalars(
        select(Territory)
        .options(selectinload(Territory.addresses), selectinload(Territory.assets), selectinload(Territory.documents))
        .where(Territory.book == target.book)
    ).all()
    by_id = {row.id: row for row in existing}
    by_number = {_catalog_source_number(row): row for row in existing if not (row.manual_overrides or {}).get("created_manual")}
    target_numbers = {snapshot.number for snapshot in target.territory_snapshots}
    try:
        for territory in existing:
            if not (territory.manual_overrides or {}).get("created_manual"):
                if "is_active" not in (territory.manual_overrides or {}):
                    territory.is_active = _catalog_source_number(territory) in target_numbers
            for asset in territory.assets:
                asset.is_published = asset.catalog_revision_id == target.id
            for document in territory.documents:
                document.is_published = document.catalog_revision_id == target.id

        for snapshot in target.territory_snapshots:
            territory = by_id.get(snapshot.territory_id or "") or by_number.get(snapshot.number)
            if territory is None:
                raise CatalogStateError(f"Identità del territorio {snapshot.number} non più disponibile.")
            item = snapshot.snapshot
            addresses = list(item.get("addresses") or [])
            zone = ensure_zone(
                db,
                name=snapshot.zone_name or _dominant_zone_name(addresses),
                actor_user_id=actor_user_id,
                audit_creation=True,
            )
            if "number" not in (territory.manual_overrides or {}):
                territory.number = snapshot.number
            territory.book = target.book
            territory.zone_id = zone.id
            overrides = territory.manual_overrides or {}
            if "title" not in overrides:
                territory.title = snapshot.title
            if "is_active" not in overrides:
                territory.is_active = True
            if "is_special" not in overrides:
                territory.is_special = bool(item.get("is_special"))
            territory.catalog_revision_id = target.id
            territory.family_count = snapshot.family_count
            territory.address_count = snapshot.address_count
            territory.quality = snapshot.quality
            territory.source_status = snapshot.source_status
            territory.route_km = snapshot.route_km
            territory.walking_diameter_km = snapshot.walking_diameter_km
            if territory.start_source != "manual":
                territory.start_latitude = snapshot.start_latitude
                territory.start_longitude = snapshot.start_longitude
                territory.start_address = snapshot.start_address
                territory.start_source = "rollback"
            territory.map_center_latitude = item.get("map_center_latitude")
            territory.map_center_longitude = item.get("map_center_longitude")
            db.execute(delete(TerritoryAddress).where(TerritoryAddress.territory_id == territory.id))
            effective_rows = _effective_address_rows(territory, addresses)
            territory.family_count = sum(int(row.get("families") or 0) for row in effective_rows)
            territory.address_count = len(effective_rows)
            for row in effective_rows:
                db.add(
                    TerritoryAddress(
                        territory_id=territory.id,
                        generation_run_id=None,
                        catalog_revision_id=target.id,
                        source_key=row["source_key"],
                        sequence=row["sequence"],
                        zone=row.get("zone"),
                        street=row.get("street"),
                        civic=row.get("civic"),
                        full_address=row["full_address"],
                        families=row["families"],
                        has_porter=row.get("has_porter", False),
                        notes=row.get("notes"),
                        latitude=row["latitude"],
                        longitude=row["longitude"],
                        geocoding=row.get("geocoding"),
                    )
                )

        current.status = CatalogRevisionStatus.rolled_back
        db.flush()
        target.status = CatalogRevisionStatus.published
        target.published_at = utcnow()
        target.published_by_user_id = actor_user_id
        record_audit(
            db,
            actor_user_id=actor_user_id,
            action="catalog_revision.rollback",
            entity_type="catalog_revision",
            entity_id=target.id,
            payload={"replaced_revision_id": current.id, "book": target.book.value},
        )
        db.commit()
        return target
    except Exception:
        db.rollback()
        raise


def revoke_share_link(db: Session, share_id: str, *, actor_user_id: str | None) -> TerritoryShareLink:
    row = db.get(TerritoryShareLink, share_id)
    if not row:
        raise ValueError("Link di condivisione non trovato.")
    if row.revoked_at is None:
        row.revoked_at = utcnow()
        record_audit(
            db,
            actor_user_id=actor_user_id,
            action="territory.share_link.revoke",
            entity_type="territory_share_link",
            entity_id=row.id,
            payload={"territory_id": row.territory_id},
        )
        db.commit()
    return row
