"""Local roster preparation, review and atomic import."""
import csv
import hashlib
import io
import json
from collections import Counter
import unicodedata
from zipfile import BadZipFile, ZipFile

from openpyxl import load_workbook
from sqlalchemy import insert, select, text

from app.models import AuditEvent, Person, uuid_str
from app.services.audit import record_audit
from app.services.catalog import _validated_person_name


MAX_ROWS = 10000
MAX_FILE = 8 * 1024 * 1024
MAX_COLUMNS = 128
MAX_TEXT = MAX_ROWS * 201


def workbook_file(raw):
    try:
        with ZipFile(io.BytesIO(raw)) as archive:
            members = archive.infolist()
            if (len(members) > 1024 or sum(item.file_size for item in members) > 64 * 1024 * 1024
                    or any("vbaproject" in item.filename.lower() for item in members)):
                raise ValueError("File Excel troppo grande o con macro")
        return load_workbook(io.BytesIO(raw), read_only=True, data_only=False, keep_links=False)
    except (BadZipFile, KeyError, OSError, TypeError) as exc:
        raise ValueError("File Excel non leggibile") from exc


def file_sheets(raw, extension):
    if extension == ".csv":
        return {"CSV": MAX_COLUMNS}
    with_workbook = workbook_file(raw)
    try:
        return {sheet.title: min(sheet.max_column or MAX_COLUMNS, MAX_COLUMNS) for sheet in with_workbook.worksheets}
    finally:
        with_workbook.close()


def extract_names(raw, extension, sheet, column, has_header):
    if not 1 <= column <= MAX_COLUMNS:
        raise ValueError("Numero di colonna non valido")
    source = []
    workbook = None
    try:
        if extension == ".csv":
            try:
                content = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                content = raw.decode("cp1252")
            try:
                dialect = csv.Sniffer().sniff(content[:4096], delimiters=";,\t")
            except csv.Error:
                dialect = csv.excel
            rows = csv.reader(io.StringIO(content), dialect)
        else:
            workbook = workbook_file(raw)
            if sheet not in workbook.sheetnames:
                raise ValueError("Foglio non trovato nel file")
            rows = workbook[sheet].iter_rows(min_col=column, max_col=column)
        for number, row in enumerate(rows, 1):
            if has_header and number == 1:
                continue
            if number > MAX_ROWS + int(has_header):
                raise ValueError("Sono consentite al massimo 10.000 righe")
            if extension == ".csv":
                value = row[column - 1] if len(row) >= column else ""
            else:
                cell = row[0]
                value = None if cell.data_type in ("f", "e") else cell.value
                if cell.data_type in ("f", "e"):
                    source.append("[cella non valida]")
                    continue
            if value is not None and not isinstance(value, str):
                source.append("[cella non valida]")
            elif isinstance(value, str) and ("\n" in value or "\r" in value or value.lstrip().startswith("=")):
                source.append("[cella non valida]")
            else:
                source.append((value or "")[:MAX_COLUMNS * 4])
    except (csv.Error, UnicodeError) as exc:
        raise ValueError("File CSV non leggibile") from exc
    finally:
        if workbook:
            workbook.close()
    return source


def _fingerprint(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False).encode()).hexdigest()


def _similar(key):
    plain = "".join(c for c in unicodedata.normalize("NFKD", key) if not unicodedata.combining(c))
    return " ".join(sorted(plain.split()))


def review_people(db, source, excluded=(), homonyms=()):
    if len(source) > MAX_ROWS:
        raise ValueError("Sono consentite al massimo 10.000 righe")
    existing = set(db.scalars(select(Person.normalized_name)))
    alternatives = {_similar(key) for key in existing}
    parsed = []
    for value in source:
        if not value.strip():
            parsed.append(("", "", "vuoto"))
            continue
        try:
            if value.strip() == "[cella non valida]" or value.lstrip().startswith("="):
                raise ValueError()
            name, key = _validated_person_name(value)
        except ValueError:
            parsed.append((value[:240], "", "problema"))
        else:
            parsed.append((name, key, ""))
    counts = Counter(key for _, key, state in parsed if not state)
    similar_counts = Counter(_similar(key) for key in counts)
    rows = []
    for index, (name, key, state) in enumerate(parsed, 1):
        if index in excluded:
            state = "escluso"
        elif not state:
            state = ("presente" if key in existing else "ripetuto" if counts[key] > 1 else "simile"
                     if _similar(key) in alternatives or similar_counts[_similar(key)] > 1 else "nuovo")
            if state in ("presente", "ripetuto", "simile") and index in homonyms:
                state = "omonimo"
        rows.append((name, state, key))
    return rows, _fingerprint(rows)


def import_review(db, source, excluded, homonyms, expected, *, actor_id, commit=True):
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("LOCK TABLE people IN SHARE ROW EXCLUSIVE MODE"))
    else:
        db.execute(text("UPDATE people SET id = id WHERE 1 = 0"))
    receipt = _fingerprint([source, sorted(excluded), sorted(homonyms)])[:32]
    previous = db.scalar(select(AuditEvent).where(AuditEvent.action == "person.bulk_import",
                                                 AuditEvent.entity_id == receipt))
    if previous:
        return {**previous.payload, "inseriti": 0, "ripetizione": True}
    rows, fingerprint = review_people(db, source, excluded, homonyms)
    if not expected or fingerprint != expected:
        raise ValueError("Fai una nuova anteprima: l’elenco, le scelte o l’anagrafica sono cambiati.")
    counts = Counter(state for _, state, _ in rows)
    new = [{"id": uuid_str(), "display_name": name, "normalized_name": key}
           for name, state, key in rows if state in ("nuovo", "omonimo")]
    if new:
        db.execute(insert(Person), new)
    report = {"letti": len(rows), "inseriti": len(new), "gia_presenti": counts["presente"],
              "possibili_duplicati": counts["simile"] + counts["ripetuto"], "omonimi_confermati": counts["omonimo"],
              "ignorati": counts["vuoto"] + counts["escluso"], "problematici": counts["problema"]}
    record_audit(db, actor_user_id=actor_id, action="person.bulk_import", entity_type="people", entity_id=receipt,
                 payload=report)
    if commit:
        db.commit()
    return report


def preview_people(db, source):
    if len(source) > MAX_TEXT:
        raise ValueError("L’elenco è troppo lungo")
    rows, fingerprint = review_people(db, source.lstrip("\ufeff").splitlines())
    return [(name, state) for name, state, _ in rows], fingerprint


def import_people(db, source, expected, *, actor_id):
    if len(source) > MAX_TEXT:
        raise ValueError("L’elenco è troppo lungo")
    return import_review(db, source.lstrip("\ufeff").splitlines(), set(), set(), expected,
                         actor_id=actor_id)["inseriti"]
