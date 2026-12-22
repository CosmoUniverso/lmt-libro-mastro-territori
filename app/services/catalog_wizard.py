"""Staging and publication of a catalog in one explicitly selected book."""
from collections import defaultdict
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import shutil
from zipfile import BadZipFile, ZipFile

import fitz
from PIL import Image, ImageOps
from sqlalchemy import func, select, text
from sqlalchemy.orm import selectinload

from app.models import Territory, TerritoryAddress, TerritoryAsset, TerritoryAssetKind, TerritoryCopy, TerritoryZone, CopyKind
from app.services.audit import record_audit
from app.services.bulk_territories import _preview_bytes, _revision, read_territory_workbook
from app.services.territory_zones import default_zone
from app.tenancy import tenant_data_root_for_session

INPUT_LIMIT = 128 * 1024 * 1024
ITEM_LIMIT = 600
TYPES = {".png", ".jpg", ".jpeg", ".pdf", ".xlsx"}
SIDES = {"front": TerritoryAssetKind.image_front, "back": TerritoryAssetKind.image_back}


def _named_number(name, default):
    match = re.search(r"(?<!\d)([0-9]{1,6})(?!\d)", Path(name).stem)
    return int(match.group()) if match else default


def _files(name, raw):
    extension = Path(name).suffix.casefold()
    if extension in TYPES:
        yield name, raw
        return
    if extension != ".zip":
        raise ValueError("Formato non supportato: usa PDF, XLSX, PNG, JPG o ZIP")
    try:
        with ZipFile(io.BytesIO(raw)) as archive:
            members = [member for member in archive.infolist() if not member.is_dir()]
            if len(members) > ITEM_LIMIT or sum(item.file_size for item in members) > INPUT_LIMIT:
                raise ValueError("Dati nello ZIP oltre il limite")
            for item in members:
                path = PurePosixPath(item.filename)
                if (path.is_absolute() or ".." in path.parts or re.search(r"[\\:]", item.filename)
                        or (item.external_attr >> 16) & 0o170000 == 0o120000
                        or item.flag_bits & 1 or item.file_size > 250 * max(item.compress_size, 1)
                        or path.suffix.casefold() not in TYPES):
                    raise ValueError("Lo ZIP contiene un elemento non consentito")
                yield path.name, archive.read(item)
    except BadZipFile as exc:
        raise ValueError("Archivio ZIP non leggibile") from exc


def _jpeg(raw):
    with Image.open(io.BytesIO(raw)) as image:
        if image.format not in ("JPEG", "PNG") or image.width * image.height > 12_000_000:
            raise ValueError("Formato o dimensioni dell’immagine non validi")
        rendered = ImageOps.exif_transpose(image).convert("RGB")
        out = io.BytesIO()
        rendered.save(out, format="JPEG", quality=94)
        return out.getvalue()


def stage_catalog(path, uploads, first, paired):
    if not 1 <= first <= 1_000_000:
        raise ValueError("Numero iniziale non valido")
    items = []
    suggested = first
    expanded = 0

    def add(label, number, slot, payload):
        if len(items) >= ITEM_LIMIT:
            raise ValueError("Troppe pagine, immagini o fogli. Dividi l’importazione.")
        key = str(len(items) + 1)
        if slot == "addresses":
            (path / f"{key}.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        else:
            (path / f"{key}.jpg").write_bytes(payload)
        zone_names = sorted({row["zone"] for row in payload if row.get("zone")}) if slot == "addresses" else []
        items.append({"id": key, "label": label[:180], "number": number, "slot": slot, "zones": zone_names})

    for name, raw in uploads:
        for label, content in _files(name, raw):
            expanded += len(content)
            if expanded > INPUT_LIMIT:
                raise ValueError("Limite cumulativo dell’importazione superato")
            suffix = Path(label).suffix.casefold()
            if suffix == ".xlsx":
                _, entries = read_territory_workbook(io.BytesIO(content), strict=True)
                for number, rows in entries.items():
                    add(f"Foglio Territorio {number}", number, "addresses", rows)
                continue
            start = _named_number(label, suggested)
            if suffix == ".pdf":
                try:
                    with fitz.open(stream=content, filetype="pdf") as doc:
                        if doc.needs_pass or not doc.page_count or doc.page_count > ITEM_LIMIT:
                            raise ValueError("PDF protetto o con numero di pagine non valido")
                        if paired and doc.page_count % 2:
                            raise ValueError("Il PDF ha pagine dispari: scegli pagine singole e abbinale nell’anteprima")
                        for index in range(doc.page_count):
                            add(f"{label} · pagina {index + 1}", start + index // (2 if paired else 1),
                                "back" if paired and index % 2 else "front", _preview_bytes(doc[index]))
                        suggested = start + (doc.page_count // 2 if paired else doc.page_count)
                except (fitz.FileDataError, RuntimeError) as exc:
                    raise ValueError("PDF non leggibile") from exc
            else:
                slot = "back" if re.search(r"retro|mappa|back", Path(label).stem, re.I) else "front"
                try:
                    add(label, start, slot, _jpeg(content))
                except (OSError, Image.DecompressionBombError) as exc:
                    raise ValueError("Immagine non leggibile") from exc
                suggested = start + 1
    if not items:
        raise ValueError("Nessuna scheda o foglio utilizzabile")
    (path / "items.json").write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    return items


def catalog_plan(db, book, items, numbers, slots, titles, zones):
    if not len(items) == len(numbers) == len(slots) == len(titles) == len(zones):
        raise ValueError("La selezione delle righe è incompleta")
    grouped = defaultdict(dict)
    for item, number, slot, title, zone in zip(items, numbers, slots, titles, zones):
        if slot == "skip":
            continue
        if not 1 <= number <= 1_000_000 or len(title) > 200:
            raise ValueError("Numero o titolo non valido")
        if (item["slot"] == "addresses" and slot != "addresses") or (item["slot"] != "addresses" and slot not in SIDES):
            raise ValueError("Contenuto incompatibile con la posizione scelta")
        entry = grouped[number]
        if slot in entry:
            raise ValueError(f"Territorio {number}: più elementi abbinati a {slot}. Correggi o escludi una riga.")
        entry[slot] = item["id"]
        for key, value in (("zone", zone), ("title", title.strip())):
            if value and entry.get(key, value) != value:
                raise ValueError(f"Territorio {number}: i dati di titolo o zona non coincidono.")
            if value:
                entry[key] = value
    if not grouped:
        raise ValueError("Seleziona almeno una scheda o un foglio")
    valid_zones = set(db.scalars(select(TerritoryZone.id).where(TerritoryZone.is_active.is_(True))))
    if any(entry.get("zone") and entry["zone"] not in valid_zones for entry in grouped.values()):
        raise ValueError("Zona non presente o archiviata")
    current = {row.number: row for row in db.scalars(select(Territory).where(
        Territory.book == book, Territory.number.in_(grouped),
    ).options(selectinload(Territory.addresses), selectinload(Territory.assets)))}
    snapshot = [(number, current[number].id, current[number].title, current[number].zone_id,
                 sorted(row.id for row in current[number].addresses),
                 sorted(asset.id for asset in current[number].assets if asset.is_published))
                for number in sorted(current)]
    stamp = hashlib.sha256(json.dumps([book.value, grouped, snapshot], sort_keys=True).encode()).hexdigest()
    return grouped, current, stamp


def publish_catalog(db, book, stage, items, values, expected, *, confirmed_updates, actor_id):
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("LOCK TABLE territories IN SHARE ROW EXCLUSIVE MODE"))
    else:
        db.execute(text("UPDATE territories SET id = id WHERE 1 = 0"))
    grouped, current, stamp = catalog_plan(db, book, items, *values)
    if not expected or expected != stamp:
        raise ValueError("Configurazione o catalogo cambiati. Aggiorna l’anteprima.")
    if current and not confirmed_updates:
        raise ValueError("Conferma gli aggiornamenti di territori esistenti")
    root = tenant_data_root_for_session(db)
    backup_folder = root / "backups"
    backup_folder.mkdir(exist_ok=True)
    backup = backup_folder / f"catalog-{book.value}-before-{stage.name}.json"
    snapshot = []
    for row in current.values():
        snapshot.append({
            "id": row.id, "number": row.number, "title": row.title, "zone_id": row.zone_id,
            "family_count": row.family_count, "address_count": row.address_count,
            "quality": row.quality, "source_status": row.source_status,
            "address_ids": [value.id for value in row.addresses],
            "assets": [{"id": a.id, "sha256": a.sha256, "path": a.storage_path, "is_published": a.is_published}
                       for a in row.assets],
        })
    if backup.exists():
        raise ValueError("Pubblicazione già tentata. Prepara una nuova anteprima e verifica il catalogo.")
    backup.write_text(json.dumps({"book": book.value, "territories": snapshot}, ensure_ascii=False), encoding="utf-8")
    final = root / "catalog_revisions" / ("guided-" + stage.name)
    final.mkdir(parents=True)
    counts = {"new": len(grouped) - len(current), "updated": len(current), "images": 0, "addresses": 0}
    try:
        revision = _revision(db, book, actor_user_id=actor_id, root=final)
        zone = default_zone(db)
        for number, entry in sorted(grouped.items()):
            row = current.get(number)
            if not row:
                row = Territory(number=number, book=book, zone_id=entry.get("zone") or zone.id,
                                title=entry.get("title") or f"Territorio {number}",
                                catalog_revision_id=revision.id)
                row.copies = [TerritoryCopy(kind=CopyKind.physical), TerritoryCopy(kind=CopyKind.digital)]
                db.add(row)
                db.flush()
            else:
                row.zone_id = entry.get("zone") or row.zone_id
                row.title = entry.get("title") or row.title
            for side, kind in SIDES.items():
                if side not in entry:
                    continue
                existing = [asset for asset in row.assets if asset.kind == kind]
                for asset in existing:
                    asset.is_published = False
                file = final / f"{number}-{side}.jpg"
                shutil.copyfile(stage / f"{entry[side]}.jpg", file)
                payload = file.read_bytes()
                db.add(TerritoryAsset(catalog_revision_id=revision.id, territory_id=row.id, territory_number=number,
                                      kind=kind, version=max((asset.version for asset in existing), default=0) + 1,
                                      storage_path=str(file), mime_type="image/jpeg", is_published=True,
                                      size_bytes=len(payload), sha256=hashlib.sha256(payload).hexdigest(),
                                      created_by_user_id=actor_id, original_name=file.name))
                counts["images"] += 1
            if "addresses" in entry and not row.addresses:
                rows = json.loads((stage / f"{entry['addresses']}.json").read_text(encoding="utf-8"))
                for address in rows:
                    db.add(TerritoryAddress(territory_id=row.id, catalog_revision_id=revision.id, **address))
                row.address_count = len(rows)
                row.family_count = sum(item["families"] for item in rows)
                counts["addresses"] += len(rows)
            elif "addresses" in entry:
                counts["address_sets_preserved"] = counts.get("address_sets_preserved", 0) + 1
            if not row.address_count and not row.addresses:
                row.quality = row.quality or "Scheda senza indirizzi strutturati"
        db.flush()
        revision.territory_count = db.scalar(select(func.count()).select_from(Territory).where(Territory.book == book))
        revision.backup_path = str(backup)
        record_audit(db, actor_user_id=actor_id, action="catalog.guided_import", entity_type="catalog_revision",
                     entity_id=revision.id, payload={"book": book.value, **counts})
        db.commit()
        return counts
    except Exception:
        db.rollback()
        shutil.rmtree(final, ignore_errors=True)
        raise
