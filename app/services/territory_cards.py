from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
import re
from typing import Iterable

from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas
from sqlalchemy.orm import Session

from app.models import Territory, TerritoryAddress
from app.services.audit import record_audit
from app.services.territory_history import capture_territories, record_reversible_operation

CARD_WIDTH_MM = 145.0
CARD_HEIGHT_MM = 95.0
CARD_PAGE_SIZE = (CARD_WIDTH_MM * mm, CARD_HEIGHT_MM * mm)
CARD_MARGIN_X = 5.0 * mm
CARD_MARGIN_Y = 4.5 * mm
# Massima leggibilita e integrita: non fondere per abitudine e non tagliare civici.
_ADDRESS_COLUMN_RATIO = 0.69
_MIN_PRINT_FONT = 7.5
_AUTO_FONT_SIZES = (9.0, 8.5, 8.0, _MIN_PRINT_FONT)
_MAX_LINES_PER_ADDRESS = 2
_MAX_AUTO_GROUP = 18


@dataclass(frozen=True)
class CardRow:
    source_keys: tuple[str, ...]
    sequences: tuple[int, ...]
    label: str
    families: int
    porter_label: str


def _clean(value: str | None) -> str:
    return " ".join((value or "").split())


def _same_street(addresses: list[TerritoryAddress]) -> bool:
    streets = {_clean(item.street).casefold() for item in addresses if _clean(item.street)}
    return len(streets) == 1 and len(streets) > 0


def _natural_civic_key(civic: str) -> tuple[tuple[int, int | str], ...]:
    """Ordine naturale per civici (2 < 9 < 10, 104/5 < 104/08 < 104/12).

    Questa chiave modifica soltanto l'etichetta stampata dei gruppi omogenei,
    NON le sequenze originali, le assegnazioni o il percorso territoriale.
    """
    tokens = re.findall(r"\d+|\D+", _clean(civic).casefold())
    return tuple((0, int(token)) if token.isdecimal() else (1, token) for token in tokens)


def _print_street_order(addresses: list[TerritoryAddress]) -> list[TerritoryAddress]:
    """Riunisce i civici della medesima via nella sola vista di stampa.

    Ordinamento stabile dei blocchi stradali per prima comparsa nel territorio,
    ordinamento naturale dei civici entro il blocco. Non altera le sequenze
    sorgenti, le coordinate, i totali o gli oggetti del catalogo.
    """
    original = sorted(addresses, key=lambda a: (a.sequence, a.source_key or ""))
    first: dict[str, int] = {}
    for index, address in enumerate(original):
        street = _clean(address.street).casefold()
        # Le righe prive di una via affidabile rimangono blocchi individuali.
        key = f"street:{street}" if street else f"unknown:{index}"
        first.setdefault(key, index)
    numbered = []
    for index, address in enumerate(original):
        street = _clean(address.street).casefold()
        key = f"street:{street}" if street else f"unknown:{index}"
        numbered.append((first[key], _natural_civic_key(address.civic or ""), index, address))
    return [address for _, _, _, address in sorted(numbered, key=lambda item: item[:3])]


def _main_civic_number(value: str | None) -> str | None:
    """Numero principale, distinto dalle sottounita: 104/8 -> 104."""
    match = re.match(r"^\s*(\d+)", value or "")
    return str(int(match.group(1))) if match else None


def _compatible_for_automatic_group(
    addresses: list[TerritoryAddress], *, protected_mains: set[str] | None = None
) -> bool:
    """Mai mischiare sottocivici 104/.. con 106/... o portieri diversi.

    Civici indipendenti senza barra possono raggrupparsi fra loro quando
    necessario; questo mantiene ad es. il gruppo Via Arcadia 9, 10, 11.
    """
    if len(addresses) < 2:
        return True
    first = addresses[0]
    if not _clean(first.street) or not _clean(first.civic):
        return False
    if any(
        _clean(a.street).casefold() != _clean(first.street).casefold()
        or bool(a.has_porter) != bool(first.has_porter)
        or not _clean(a.civic)
        or _clean(a.full_address).casefold() != f"{_clean(a.street)} {_clean(a.civic)}".casefold()
        for a in addresses
    ):
        return False
    structured = [a for a in addresses if "/" in (a.civic or "")]
    if structured:
        main = _main_civic_number(structured[0].civic)
        return main is not None and all(_main_civic_number(a.civic) == main for a in addresses)
    # Se esistono sottocivici dello stesso edificio nel territorio,
    # il suo civico principale non va unito ad altri numeri indipendenti.
    mains = {_main_civic_number(a.civic) for a in addresses}
    if len(mains) > 1 and (mains & (protected_mains or set())):
        return False
    return True


def _group_label(addresses: list[TerritoryAddress]) -> str:
    ordered = sorted(addresses, key=lambda item: item.sequence)
    if (len(ordered) > 1 and _same_street(ordered)
            and all(_clean(item.civic) for item in ordered)
            and all(_clean(item.full_address).casefold() == f"{_clean(item.street)} {_clean(item.civic)}".casefold() for item in ordered)):
        street = _clean(ordered[0].street)
        # Solo presentazione: non altera source_keys, famiglie, portiere o
        # l'ordine delle righe. Le cifre vengono confrontate numericamente.
        ordered_for_label = sorted(ordered, key=lambda item: _natural_civic_key(item.civic or ""))
        civics = ", ".join(_clean(item.civic) for item in ordered_for_label)
        return f"{street} {civics}".strip()
    return " · ".join(_clean(item.full_address) for item in ordered)


def _to_row(addresses: list[TerritoryAddress]) -> CardRow:
    ordered = sorted(addresses, key=lambda item: item.sequence)
    if len({bool(item.has_porter) for item in ordered}) != 1:
        raise ValueError("Non si possono unire indirizzi con PORTIERE diverso (Sì/No).")
    return CardRow(
        source_keys=tuple(item.source_key for item in ordered),
        sequences=tuple(item.sequence for item in ordered),
        label=_group_label(ordered),
        families=sum(max(0, int(item.families or 0)) for item in ordered),
        porter_label="Sì" if bool(ordered[0].has_porter) else "No",
    )


def _address_map(territory: Territory) -> dict[str, TerritoryAddress]:
    return {item.source_key: item for item in territory.addresses}


def _rows_from_source_groups(territory: Territory, groups: Iterable[Iterable[str]]) -> list[CardRow]:
    by_key = _address_map(territory)
    used: set[str] = set()
    result: list[CardRow] = []
    for keys in groups:
        selected: list[TerritoryAddress] = []
        for key in keys:
            if key in used or key not in by_key:
                continue
            used.add(key)
            selected.append(by_key[key])
        if selected:
            # Compatibilita vecchi raggruppamenti manuali: non produrre mai "Misto".
            chunk = [selected[0]]
            for address in selected[1:]:
                if bool(address.has_porter) != bool(chunk[-1].has_porter):
                    result.append(_to_row(chunk))
                    chunk = []
                chunk.append(address)
            if chunk:
                result.append(_to_row(chunk))
    for item in sorted(territory.addresses, key=lambda row: row.sequence):
        if item.source_key not in used:
            result.append(_to_row([item]))
    return result


def _card_geometry() -> tuple[float, float]:
    """Larghezza testo indirizzo e spazio verticale disponibile, in punti PDF."""
    width, height = CARD_PAGE_SIZE
    table_width = width - 2 * CARD_MARGIN_X
    text_width = table_width * _ADDRESS_COLUMN_RATIO - 4.4 * mm
    top = height - CARD_MARGIN_Y
    table_top = top - 33
    header_h = 7.2 * mm
    bottom = CARD_MARGIN_Y + 1.2 * mm
    return text_width, table_top - header_h - bottom


def _wrap_address(value: str, *, font_size: float, max_width: float) -> list[str]:
    """A capo solo tra parole/civici, mai tagli o puntini di sospensione."""
    words = value.split()
    if not words:
        return [""]
    lines: list[str] = []
    current = ""
    for word in words:
        if stringWidth(word, "Helvetica", font_size) > max_width:
            raise ValueError(f"Indirizzo troppo lungo per la scheda: {word}")
        candidate = f"{current} {word}" if current else word
        if stringWidth(candidate, "Helvetica", font_size) <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    if len(lines) > _MAX_LINES_PER_ADDRESS:
        raise ValueError(f"Indirizzo richiede {len(lines)} righe: {value}")
    return lines


def _row_height(font_size: float, line_count: int) -> float:
    # L'altezza dipende da quante linee servono davvero, non da una quota fissa.
    return max(4.45 * mm, font_size * 1.17 * line_count + 3.4)


def _row_measure(row: CardRow, *, font_size: float, text_width: float) -> tuple[list[str], float]:
    lines = _wrap_address(row.label, font_size=font_size, max_width=text_width)
    return lines, _row_height(font_size, len(lines))


def _optimise_auto_groups(addresses: list[TerritoryAddress], *, font_size: float) -> tuple[int, int, list[list[str]]] | None:
    """DP: massimo numero di righe integre nel foglio, gruppi omogenei per portiere.

    Il vincolo di altezza e' reale; unendo due righe si possono creare due linee
    tipografiche, quindi il numero di righe tabellari da solo non basta.
    """
    text_width, height_budget = _card_geometry()
    budget_half_points = int(height_budget * 2 - 0.01)
    n = len(addresses)
    street_buildings: dict[str, set[str]] = {}
    for item in addresses:
        base = _main_civic_number(item.civic)
        if base and '/' in (item.civic or ''):
            street_buildings.setdefault(_clean(item.street).casefold(), set()).add(base)
    # indice => altezza(mezzi punti) => (numero righe, penalita, gruppi)
    states: list[dict[int, tuple[int, int, list[list[str]]]]] = [{} for _ in range(n + 1)]
    states[0][0] = (0, 0, [])
    for i in range(n):
        if not states[i]:
            continue
        candidates: list[tuple[int, int, list[str]]] = []
        for j in range(i + 1, min(n, i + _MAX_AUTO_GROUP) + 1):
            selected = addresses[i:j]
            first = selected[0]
            if j > i + 1 and not _compatible_for_automatic_group(
                selected, protected_mains=street_buildings.get(_clean(first.street).casefold(), set())
            ):
                break
            try:
                row = _to_row(selected)
                _, row_height = _row_measure(row, font_size=font_size, text_width=text_width)
            except ValueError:
                # Aggiungere civici non accorcia il testo: altri j non funzionano.
                break
            # arrotondamento conservativo a mezzo punto
            half_points = int(row_height * 2 + 0.999999)
            candidates.append((j, half_points, [a.source_key for a in selected]))
        for height, (rows, penalty, groups) in states[i].items():
            for j, row_cost, keys in candidates:
                h = height + row_cost
                if h > budget_half_points:
                    continue
                score = (rows + 1, penalty + (len(keys) - 1) ** 2)
                incumbent = states[j].get(h)
                if incumbent is None or score[0] > incumbent[0] or (score[0] == incumbent[0] and score[1] < incumbent[1]):
                    states[j][h] = (score[0], score[1], groups + [keys])
        # Elimina le soluzioni dominate: piu' alte e con meno righe.
        for j, _, _ in candidates:
            if len(states[j]) > 1:
                best_rows = -1
                best_penalty = 10**12
                pruned: dict[int, tuple[int, int, list[list[str]]]] = {}
                for height, data in sorted(states[j].items()):
                    r, p, _ = data
                    if r > best_rows or (r == best_rows and p < best_penalty):
                        pruned[height] = data
                        best_rows, best_penalty = r, p
                states[j] = pruned
    if not states[n]:
        return None
    height, (rows, penalty, groups) = max(
        states[n].items(), key=lambda pair: (pair[1][0], -pair[1][1], -pair[0])
    )
    return rows, penalty, groups


def automatic_groups(territory: Territory) -> list[list[str]]:
    """Ordina per via e civico SOLO il retro, raggruppa soltanto se necessario.

    Mantiene isolati i numeri principali nei sottocivici con barra; no Misto,
    nessuna ellissi. Se non entra, blocca la stampa (non sacrifica i dati).
    """
    addresses = _print_street_order(list(territory.addresses))
    if not addresses:
        return []
    choices = []
    for size in _AUTO_FONT_SIZES:
        candidate = _optimise_auto_groups(addresses, font_size=size)
        if candidate is not None:
            rows, penalty, groups = candidate
            choices.append((rows, size, -penalty, groups))
    if not choices:
        raise ValueError(
            f"T{territory.number:03d}: gli indirizzi non entrano senza tagli "
            "e senza raggruppare portieri diversi. Richiede composizione manuale o revisione."
        )
    return max(choices, key=lambda item: item[:3])[3]


def card_rows(territory: Territory) -> list[CardRow]:
    config = dict((territory.manual_overrides or {}).get("card_layout") or {})
    groups = config.get("groups")
    # In manual mode the saved groups are authoritative. In automatic mode the
    # groups are recomputed from the current rows every time, so later adds,
    # deletes and moves cannot leave a stale layout behind.
    if config.get("mode") == "manual" and isinstance(groups, list) and groups:
        return _rows_from_source_groups(territory, groups)
    return _rows_from_source_groups(territory, automatic_groups(territory))


def grouping_spec(territory: Territory) -> str:
    config = dict((territory.manual_overrides or {}).get("card_layout") or {})
    groups = config.get("groups")
    if config.get("mode") != "manual" or not isinstance(groups, list) or not groups:
        groups = automatic_groups(territory)
    by_key = _address_map(territory)
    lines: list[str] = []
    used: set[str] = set()
    for group in groups:
        seqs = []
        for key in group:
            item = by_key.get(key)
            if item and key not in used:
                used.add(key)
                seqs.append(item.sequence)
        if seqs:
            lines.append(",".join(str(value) for value in seqs))
    for item in sorted(territory.addresses, key=lambda row: row.sequence):
        if item.source_key not in used:
            lines.append(str(item.sequence))
    return "\n".join(lines)


def _parse_manual_spec(territory: Territory, spec: str) -> list[list[str]]:
    by_sequence = {item.sequence: item for item in territory.addresses}
    groups: list[list[str]] = []
    seen: set[int] = set()
    for line_no, raw in enumerate(spec.splitlines(), start=1):
        clean = raw.strip()
        if not clean:
            continue
        tokens = [token for token in re.split(r"[\s,;]+", clean) if token]
        try:
            sequences = [int(token) for token in tokens]
        except ValueError as exc:
            raise ValueError(f"Riga {line_no}: usa solo numeri di riga separati da virgole.") from exc
        if not sequences:
            continue
        selected: list[str] = []
        for sequence in sequences:
            if sequence in seen:
                raise ValueError(f"La riga {sequence} compare in più gruppi.")
            address = by_sequence.get(sequence)
            if not address:
                raise ValueError(f"La riga {sequence} non esiste in questo territorio.")
            seen.add(sequence)
            selected.append(address.source_key)
        if len({bool(by_sequence[n].has_porter) for n in sequences}) > 1:
            raise ValueError(f"Riga {line_no}: il gruppo contiene portieri Sì e No; separa i civici.")
        groups.append(selected)
    if not groups:
        raise ValueError("Inserisci almeno un gruppo.")
    # Le righe omesse restano singole, così il manuale è pratico e non distruttivo.
    for item in sorted(territory.addresses, key=lambda row: row.sequence):
        if item.sequence not in seen:
            groups.append([item.source_key])
    return groups


def save_manual_layout(db: Session, territory_id: str, *, spec: str, actor_user_id: str | None) -> Territory:
    territory = db.get(Territory, territory_id)
    if not territory:
        raise ValueError("Territorio non trovato.")
    before_history = capture_territories(db, [territory.id], include_addresses=True)
    groups = _parse_manual_spec(territory, spec)
    overrides = dict(territory.manual_overrides or {})
    before = overrides.get("card_layout")
    overrides["card_layout"] = {
        "mode": "manual",
        "width_mm": CARD_WIDTH_MM,
        "height_mm": CARD_HEIGHT_MM,
        "groups": groups,
    }
    territory.manual_overrides = overrides
    record_audit(
        db,
        actor_user_id=actor_user_id,
        action="territory.card_layout.manual",
        entity_type="territory",
        entity_id=territory.id,
        payload={"before": before, "after": overrides["card_layout"]},
    )
    after_history = capture_territories(db, [territory.id], include_addresses=True)
    record_reversible_operation(
        db, root_territory_id=territory.id, label="Composizione manuale scheda",
        before=before_history, after=after_history, actor_user_id=actor_user_id,
    )
    db.commit()
    return territory


def save_automatic_layout(db: Session, territory_id: str, *, actor_user_id: str | None) -> Territory:
    territory = db.get(Territory, territory_id)
    if not territory:
        raise ValueError("Territorio non trovato.")
    before_history = capture_territories(db, [territory.id], include_addresses=True)
    groups = automatic_groups(territory)
    overrides = dict(territory.manual_overrides or {})
    before = overrides.get("card_layout")
    overrides["card_layout"] = {
        "mode": "auto",
        "width_mm": CARD_WIDTH_MM,
        "height_mm": CARD_HEIGHT_MM,
    }
    territory.manual_overrides = overrides
    record_audit(
        db,
        actor_user_id=actor_user_id,
        action="territory.card_layout.auto",
        entity_type="territory",
        entity_id=territory.id,
        payload={"before": before, "after": overrides["card_layout"], "effective_groups": groups},
    )
    after_history = capture_territories(db, [territory.id], include_addresses=True)
    record_reversible_operation(
        db, root_territory_id=territory.id, label="Composizione automatica scheda",
        before=before_history, after=after_history, actor_user_id=actor_user_id,
    )
    db.commit()
    return territory


def reset_card_layout(db: Session, territory_id: str, *, actor_user_id: str | None) -> Territory:
    territory = db.get(Territory, territory_id)
    if not territory:
        raise ValueError("Territorio non trovato.")
    before_history = capture_territories(db, [territory.id], include_addresses=True)
    overrides = dict(territory.manual_overrides or {})
    before = overrides.pop("card_layout", None)
    territory.manual_overrides = overrides
    record_audit(
        db,
        actor_user_id=actor_user_id,
        action="territory.card_layout.reset",
        entity_type="territory",
        entity_id=territory.id,
        payload={"before": before},
    )
    after_history = capture_territories(db, [territory.id], include_addresses=True)
    record_reversible_operation(
        db, root_territory_id=territory.id, label="Ripristino composizione automatica",
        before=before_history, after=after_history, actor_user_id=actor_user_id,
    )
    db.commit()
    return territory


def update_territory_address(
    db: Session,
    territory_id: str,
    address_id: str,
    *,
    actor_user_id: str | None,
    zone: str | None,
    street: str | None,
    civic: str | None,
    full_address: str,
    families: int,
    notes: str | None,
    has_porter: bool,
) -> TerritoryAddress:
    territory = db.get(Territory, territory_id)
    address = db.get(TerritoryAddress, address_id)
    if not territory or not address or address.territory_id != territory.id:
        raise ValueError("Riga indirizzo non trovata.")
    before_history = capture_territories(db, [territory.id], include_addresses=True)
    full = _clean(full_address)
    if not full:
        raise ValueError("L'indirizzo completo non può essere vuoto.")
    if families < 0:
        raise ValueError("Il numero di famiglie non può essere negativo.")
    before = {
        "zone": address.zone,
        "street": address.street,
        "civic": address.civic,
        "full_address": address.full_address,
        "families": address.families,
        "notes": address.notes,
        "has_porter": address.has_porter,
    }
    address.zone = _clean(zone) or None
    address.street = _clean(street) or None
    address.civic = _clean(civic) or None
    address.full_address = full[:500]
    address.families = families
    address.notes = (notes or "").strip() or None
    address.has_porter = bool(has_porter)

    overrides = dict(territory.manual_overrides or {})
    address_overrides = dict(overrides.get("address_overrides") or {})
    address_overrides[address.source_key] = {
        "zone": address.zone,
        "street": address.street,
        "civic": address.civic,
        "full_address": address.full_address,
        "families": address.families,
        "notes": address.notes,
        "has_porter": address.has_porter,
    }
    overrides["address_overrides"] = address_overrides
    manual_addresses = dict(overrides.get("manual_addresses") or {})
    if address.source_key in manual_addresses:
        payload = dict(manual_addresses[address.source_key])
        payload.update({
            "sequence": address.sequence,
            "zone": address.zone,
            "street": address.street,
            "civic": address.civic,
            "full_address": address.full_address,
            "families": address.families,
            "notes": address.notes,
            "has_porter": address.has_porter,
            "latitude": address.latitude,
            "longitude": address.longitude,
            "geocoding": address.geocoding,
        })
        manual_addresses[address.source_key] = payload
        overrides["manual_addresses"] = manual_addresses
    territory.manual_overrides = overrides
    territory.family_count = sum(int(item.families or 0) for item in territory.addresses)
    territory.address_count = len(territory.addresses)
    after = address_overrides[address.source_key]
    record_audit(
        db,
        actor_user_id=actor_user_id,
        action="territory.address.update",
        entity_type="territory_address",
        entity_id=address.id,
        payload={"territory_id": territory.id, "source_key": address.source_key, "before": before, "after": after},
    )
    after_history = capture_territories(db, [territory.id], include_addresses=True)
    record_reversible_operation(
        db, root_territory_id=territory.id, label=f"Modifica indirizzo {address.sequence}",
        before=before_history, after=after_history, actor_user_id=actor_user_id,
    )
    db.commit()
    return address


def _print_layout(rows: list[CardRow]) -> tuple[float, list[tuple[list[str], float]]]:
    text_width, available_height = _card_geometry()
    for font_size in _AUTO_FONT_SIZES:
        try:
            measurements = [_row_measure(row, font_size=font_size, text_width=text_width) for row in rows]
        except ValueError:
            continue
        if sum(height for _, height in measurements) <= available_height + 0.01:
            return font_size, measurements
    raise ValueError(
        "Retro non stampabile senza nascondere civici: lo spazio 145x95 mm "
        "non basta. Dividi il territorio o correggi i gruppi manualmente."
    )


def _clip_text(value: str, *, font: str, size: float, max_width: float) -> str:
    # L'ellissi resta consentita SOLO sul titolo della congregazione, mai sugli indirizzi.
    if stringWidth(value, font, size) <= max_width:
        return value
    suffix = "…"
    clean = value
    while clean and stringWidth(clean + suffix, font, size) > max_width:
        clean = clean[:-1]
    return clean.rstrip() + suffix


def render_card_pdf(territory: Territory, *, congregation_name: str | None = None) -> bytes:
    """Genera il retro fisico 145×95 mm nello stile tabella territorio."""
    rows = card_rows(territory)
    font_size, measurements = _print_layout(rows)
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=CARD_PAGE_SIZE, pageCompression=1)
    width, height = CARD_PAGE_SIZE
    left = CARD_MARGIN_X
    right = width - CARD_MARGIN_X
    top = height - CARD_MARGIN_Y
    table_width = right - left

    pdf.setTitle(f"Territorio {territory.number:03d} - retro 145x95mm")
    congregation = _clean(congregation_name) or "Congregazione"
    if congregation.casefold() != "congregazione" and not congregation.casefold().startswith("congregazione "):
        congregation = f"Congregazione {congregation}"
    pdf.setFont("Helvetica-Bold", 14)
    pdf.drawCentredString(width / 2, top - 9, _clip_text(congregation, font="Helvetica-Bold", size=14, max_width=table_width))
    pdf.setFont("Helvetica-Bold", 10.5)
    pdf.drawCentredString(width / 2, top - 23, f"Territorio N.{territory.number}")

    table_top = top - 33
    header_h = 7.2 * mm
    address_w = table_width * _ADDRESS_COLUMN_RATIO
    families_w = table_width * (1.0 - _ADDRESS_COLUMN_RATIO) / 2.0
    porter_w = table_width - address_w - families_w
    x1 = left + address_w
    x2 = x1 + families_w

    pdf.setFillColor(colors.HexColor("#4D70B8"))
    pdf.rect(left, table_top - header_h, table_width, header_h, stroke=0, fill=1)
    pdf.setFillColor(colors.white)
    pdf.setFont("Helvetica-Bold", 8.7)
    baseline = table_top - header_h + 2.1 * mm
    pdf.drawString(left + 2.2 * mm, baseline, "INDIRIZZO")
    pdf.drawCentredString(x1 + families_w / 2, baseline, "FAMIGLIE")
    pdf.drawCentredString(x2 + porter_w / 2, baseline, "PORTIERE")

    pdf.setStrokeColor(colors.HexColor("#8090AA"))
    pdf.setLineWidth(0.35)
    pdf.rect(left, table_top - header_h, table_width, header_h, stroke=1, fill=0)
    pdf.line(x1, table_top, x1, table_top - header_h)
    pdf.line(x2, table_top, x2, table_top - header_h)

    body_bottom = CARD_MARGIN_Y + 1.2 * mm
    available = table_top - header_h - body_bottom
    if sum(row_height for _, row_height in measurements) > available + 0.01:
        raise ValueError("Le righe del retro superano l'area di stampa.")
    y_top = table_top - header_h
    text_size = font_size
    for idx, (row, (label_lines, row_h)) in enumerate(zip(rows, measurements)):
        y_bottom = y_top - row_h
        if idx % 2 == 0:
            pdf.setFillColor(colors.HexColor("#F4F5F7"))
            pdf.rect(left, y_bottom, table_width, row_h, stroke=0, fill=1)
        pdf.setStrokeColor(colors.HexColor("#B6BEC9"))
        pdf.rect(left, y_bottom, table_width, row_h, stroke=1, fill=0)
        pdf.line(x1, y_top, x1, y_bottom)
        pdf.line(x2, y_top, x2, y_bottom)
        text_y = y_bottom + (row_h - text_size) / 2 + text_size * 0.18
        pdf.setFillColor(colors.HexColor("#20242B"))
        pdf.setFont("Helvetica", text_size)
        line_step = text_size * 1.17
        label_y = y_bottom + (row_h + (len(label_lines) - 1) * line_step) / 2 - text_size * 0.35
        for label in label_lines:
            pdf.drawString(left + 2.2 * mm, label_y, label)
            label_y -= line_step
        pdf.setFont("Helvetica-Bold", text_size)
        pdf.drawCentredString(x1 + families_w / 2, text_y, str(row.families))
        pdf.setFont("Helvetica", text_size)
        pdf.drawCentredString(x2 + porter_w / 2, text_y, row.porter_label)
        y_top = y_bottom

    pdf.showPage()
    pdf.save()
    return buffer.getvalue()
