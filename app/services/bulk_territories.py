"""Importazione catalogo cartaceo PDF e dati XLSX; nessuna dipendenza dal generatore.

Un PDF fronte/retro produce esclusivamente immagini, non indirizzi inventati.
Gli indirizzi modificabili richiedono un workbook verificabile.
"""
from __future__ import annotations

import hashlib
import io
import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO

import fitz
from PIL import Image
from openpyxl import load_workbook
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    CatalogImportMode, CatalogRevision, CatalogRevisionStatus, CatalogSourceType,
    CopyKind, Territory, TerritoryAddress, TerritoryAsset, TerritoryAssetKind,
    TerritoryBook, TerritoryCopy,
)
from app.services.audit import record_audit
from app.services.catalog_imports import active_revision
from app.services.territory_zones import default_zone
from app.tenancy import tenant_data_root_for_session


class BulkImportError(ValueError):
    pass


PDF_MAX_BYTES = 100 * 1024 * 1024
XLSX_MAX_BYTES = 30 * 1024 * 1024
PDF_MAX_PAGES = 2000


def _read_limited(src: BinaryIO, limit: int) -> bytes:
    result = bytearray()
    while block := src.read(1024 * 1024):
        result.extend(block)
        if len(result) > limit:
            raise BulkImportError(f"File oltre il limite di {limit // (1024 * 1024)} MiB")
    return bytes(result)


def _revision(db: Session, book: TerritoryBook, *, actor_user_id: str | None, root: Path) -> CatalogRevision:
    revision = active_revision(db, book)
    if revision:
        return revision
    revision = CatalogRevision(
        book=book,
        label="Archivio schede PDF (importazione manuale)",
        source_type=CatalogSourceType.imported,
        import_mode=CatalogImportMode.initial,
        status=CatalogRevisionStatus.published,
        staging_dir=str(root),
        published_dir=str(root),
        territory_count=0,
        address_count=0,
        family_count=0,
        created_by_user_id=actor_user_id,
        published_by_user_id=actor_user_id,
        published_at=datetime.now(timezone.utc),
    )
    db.add(revision)
    db.flush()
    return revision


def _preview_bytes(page: fitz.Page) -> bytes:
    """Rasterizza: non eseguiamo codice PDF e non presentiamo PDF non affidabili al browser."""
    if (page.rect.width < 50 or page.rect.height < 50
            or page.rect.width * page.rect.height * 4 > 12_000_000):
        raise BulkImportError("Pagina con dimensioni non valide")
    pix = page.get_pixmap(matrix=fitz.Matrix(2.0, 2.0), alpha=False, colorspace=fitz.csRGB)
    if pix.width * pix.height > 12_000_000:
        raise BulkImportError("Pagina PDF troppo grande per essere elaborata in sicurezza")
    image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    out = io.BytesIO()
    image.save(out, "JPEG", quality=91, optimize=True)
    return out.getvalue()


def import_pdf_sheets(
    db: Session, *, source: BinaryIO, filename: str, book: TerritoryBook,
    first_number: int = 1, update_existing: bool = False,
    actor_user_id: str | None,
    commit: bool = True,
) -> dict:
    """Importa coppie consecutive: pagina dispari=fronte tabella, pari=retro mappa.

    Non modifica zona, indirizzi, uscite o identità dei territori esistenti.
    Salvataggio DB unico + rimozione degli asset su errore.
    """
    raw = _read_limited(source, PDF_MAX_BYTES)
    if not raw.startswith(b"%PDF-"):
        raise BulkImportError("Il file non è un PDF valido")
    if first_number < 1:
        raise BulkImportError("Numero iniziale non valido")
    try:
        doc = fitz.open(stream=raw, filetype="pdf")
    except Exception as exc:
        raise BulkImportError("Impossibile leggere il PDF") from exc
    with doc:
        pages = doc.page_count
        if not pages or pages % 2 or pages > PDF_MAX_PAGES:
            raise BulkImportError("Il PDF deve avere un numero PARI di pagine (fronte/retro), massimo 2000")
        if doc.needs_pass:
            raise BulkImportError("PDF protetto da password non supportato")
        count = pages // 2
        numbers = list(range(first_number, first_number + count))
        existing = {
            t.number: t for t in db.scalars(
                select(Territory).where(Territory.book == book, Territory.number.in_(numbers))
            ).all()
        }
        if existing and not update_existing:
            preview = ", ".join(map(str, sorted(existing)[:12]))
            raise BulkImportError(
                f"Importazione annullata: {len(existing)} numeri già presenti ({preview}). "
                "Per sostituire SOLO le immagini usa l'opzione dedicata."
            )
        root = tenant_data_root_for_session(db).resolve() / "territory_pdf_imports"
        root.mkdir(parents=True, exist_ok=True)
        uid = uuid.uuid4().hex
        stage = root / (".staging-" + uid)
        final = root / uid
        stage.mkdir()
        created = 0
        updated = 0
        try:
            # Preparo tutti i file prima di scrivere sul DB: un PDF corrotto non crea territori parziali.
            metadata = []
            for idx, num in enumerate(numbers):
                for offset, kind in ((0, TerritoryAssetKind.image_front), (1, TerritoryAssetKind.image_back)):
                    payload = _preview_bytes(doc[idx * 2 + offset])
                    name = f"territorio_{num:03d}_{'fronte' if offset == 0 else 'retro'}.jpg"
                    (stage / name).write_bytes(payload)
                    metadata.append((num, kind, name, hashlib.sha256(payload).hexdigest(), len(payload)))
            stage.rename(final)
            zone = default_zone(db)
            rev = _revision(db, book, actor_user_id=actor_user_id, root=root)
            for num in numbers:
                territory = existing.get(num)
                if territory is None:
                    territory = Territory(
                        number=num, book=book, zone_id=zone.id, title=f"Territorio {num}",
                        quality="Scheda PDF importata; dati tabellari da verificare",
                        source_status="PDF_SENZA_TESTO_STRUTTURATO",
                        manual_overrides={"pdf_imported": True},
                    )
                    territory.copies = [TerritoryCopy(kind=CopyKind.physical), TerritoryCopy(kind=CopyKind.digital)]
                    db.add(territory)
                    db.flush()
                    created += 1
                else:
                    updated += 1
                for num2, kind, name, digest, size in metadata[(num - first_number) * 2:(num - first_number) * 2 + 2]:
                    old = db.scalars(select(TerritoryAsset).where(
                        TerritoryAsset.territory_id == territory.id,
                        TerritoryAsset.kind == kind,
                    )).all()
                    for asset in old:
                        asset.is_published = False
                    version = 1 + max((a.version for a in old), default=0)
                    db.add(TerritoryAsset(
                        catalog_revision_id=rev.id,
                        territory_id=territory.id,
                        territory_number=num,
                        kind=kind,
                        version=version,
                        original_name=name,
                        storage_path=str(final / name),
                        mime_type="image/jpeg",
                        size_bytes=size,
                        sha256=digest,
                        is_published=True,
                        download_allowed=True,
                        created_by_user_id=actor_user_id,
                    ))
            rev.territory_count = db.scalar(select(func.count()).select_from(Territory).where(Territory.book == book)) or 0
            record_audit(
                db, actor_user_id=actor_user_id, action="territory.pdf_bulk_import",
                entity_type="catalog_revision", entity_id=rev.id,
                payload={
                    "source_filename": Path(filename).name[:200],
                    "sha256_pdf": hashlib.sha256(raw).hexdigest(),
                    "pages": pages, "count": count, "created": created, "updated_images_only": updated,
                    "numbering_assumed_from_page_order": True,
                    "addresses_extracted": False,
                },
            )
            if commit:
                db.commit()
            else:
                db.flush()
            return {"pages": pages, "territories": count, "created": created, "updated": updated, "pdf_sha256": hashlib.sha256(raw).hexdigest()}
        except Exception:
            db.rollback()
            shutil.rmtree(stage, ignore_errors=True)
            shutil.rmtree(final, ignore_errors=True)
            raise


_SHEET_RE = re.compile(r"^territorio\s*0*(\d+)$", re.IGNORECASE)


def _clean(value: object, limit: int) -> str:
    return str(value or "").strip()[:limit]


def read_territory_workbook(source: BinaryIO, *, strict=False):
    raw = _read_limited(source, XLSX_MAX_BYTES)
    if not raw.startswith(b"PK"):
        raise BulkImportError("Il file deve essere un XLSX valido")
    try:
        if strict:
            from app.services.people_import import workbook_file
            workbook = workbook_file(raw)
        else:
            workbook = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    except Exception as exc:
        raise BulkImportError("File Excel non leggibile") from exc
    entries: dict[int, list[dict]] = {}
    try:
        for sheet in workbook:
            m = _SHEET_RE.fullmatch(sheet.title.strip())
            if not m:
                continue
            number = int(m.group(1))
            if number in entries:
                raise BulkImportError(f"Territorio {number} presente in più fogli")
            if (sheet.max_column or 0) > 128:
                raise BulkImportError('Foglio con troppe colonne')
            header = next(sheet.iter_rows(min_row=1, max_row=1, values_only=True), ())
            norm = {str(v or "").strip().casefold(): i for i, v in enumerate(header)}
            required = ["indirizzo completo", "n. famiglie"]
            if any(label not in norm for label in required):
                raise BulkImportError(f"Foglio {sheet.title}: mancano colonne {required}")
            if sheet.max_row and sheet.max_row > 5000:
                raise BulkImportError(f"Foglio {sheet.title} troppo grande")
            rows = []
            for row_idx, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), 2):
                if strict and any(isinstance(value, str) and value.startswith('=') for value in row):
                    raise BulkImportError(f'{sheet.title}, riga {row_idx}: sostituisci le formule con valori')
                def get(label: str):
                    i = norm.get(label)
                    return row[i] if i is not None and i < len(row) else None
                address = _clean(get("indirizzo completo"), 500)
                if not address:
                    continue
                families_raw = get("n. famiglie")
                try:
                    families = int(families_raw)
                    if families < 0 or str(families_raw).strip() not in (str(families), f"{families}.0") and not isinstance(families_raw, int):
                        raise ValueError()
                except (ValueError, TypeError):
                    raise BulkImportError(f"{sheet.title}, riga {row_idx}: N. famiglie non valido")
                port = _clean(get("portiere"), 20).casefold()
                if port not in {"sì", "si", "no", "", "true", "false", "1", "0"}:
                    raise BulkImportError(f"{sheet.title}, riga {row_idx}: portiere non valido")
                rows.append({
                    "source_key": hashlib.sha256(f"xlsx:{number}:{row_idx}:{address}".encode()).hexdigest()[:64],
                    "sequence": len(rows) + 1,
                    "zone": _clean(get("zona"), 200) or None,
                    "street": _clean(get("via"), 300) or None,
                    "civic": _clean(get("civico"), 100) or None,
                    "full_address": address,
                    "families": families,
                    "has_porter": port in {"si", "sì", "true", "1"},
                    "notes": _clean(get("note"), 10000) or None,
                    "latitude": None,
                    "longitude": None,
                    "geocoding": "non_disponibile_nel_workbook",
                })
            entries[number] = rows
    finally:
        workbook.close()
    if not entries:
        raise BulkImportError("Nessun foglio 'Territorio 001' ... trovato; verificare il formato del workbook V16")
    return raw, entries


def import_territory_workbook(
    db: Session, *, source: BinaryIO, filename: str, book: TerritoryBook,
    actor_user_id: str | None,
    commit: bool = True,
) -> dict:
    """Aggiunge indirizzi editabili da fogli 'Territorio NNN'. Non modifica le righe esistenti.

    Gli XLSX senza dati geografici usano NULL (mai coordinate 0,0 inventate).
    """
    raw, entries = read_territory_workbook(source)
    territories = {t.number: t for t in db.scalars(
        select(Territory).where(Territory.book == book, Territory.number.in_(entries))
    ).all()}
    missing = sorted(set(entries) - set(territories))
    if missing:
        raise BulkImportError(f"Prima importare le schede PDF: mancano i territori {missing[:12]}")
    existing_numbers = set(db.scalars(select(Territory.number).where(Territory.book == book)).all())
    absent_from_workbook = sorted(existing_numbers - set(entries))
    if absent_from_workbook:
        raise BulkImportError(
            "Workbook incompleto rispetto ai territori del libro: mancano i fogli "
            + ", ".join(map(str, absent_from_workbook[:12]))
            + ". Nessun dato modificato."
        )
    busy = []
    for number, territory in territories.items():
        if db.scalar(select(func.count()).select_from(TerritoryAddress).where(TerritoryAddress.territory_id == territory.id)):
            busy.append(number)
    if busy:
        raise BulkImportError(f"Indirizzi già presenti nei territori {sorted(busy)[:12]}: importazione non distruttiva annullata")
    root = tenant_data_root_for_session(db).resolve()
    revision = active_revision(db, book)
    # Non inventiamo una revisione: il PDF deve essere stato importato prima.
    if not revision:
        raise BulkImportError("Non è presente un catalogo pubblicato: importa prima le schede PDF")
    try:
        total_rows = 0
        total_families = 0
        for number, rows in entries.items():
            territory = territories[number]
            for row in rows:
                db.add(TerritoryAddress(territory_id=territory.id, catalog_revision_id=revision.id, **row))
            territory.address_count = len(rows)
            territory.family_count = sum(r["families"] for r in rows)
            total_rows += len(rows)
            total_families += territory.family_count
            territory.quality = "Dati Excel importati; verificare confronto con PDF"
        record_audit(
            db, actor_user_id=actor_user_id,
            action="territory.workbook_bulk_import", entity_type="catalog_revision", entity_id=revision.id,
            payload={"filename": Path(filename).name[:200], "sha256": hashlib.sha256(raw).hexdigest(),
                     "territories": len(entries), "addresses": total_rows, "families": total_families,
                     "zone_unchanged": True, "coordinates_unknown": True},
        )
        if commit:
            db.commit()
        else:
            db.flush()
        return {"territories": len(entries), "addresses": total_rows, "families": total_families}
    except Exception:
        db.rollback()
        raise
