"""Audit non distruttivo dei workbook territoriali: criticità + proposte da approvare.

Nessuna proposta modifica il workbook o il database. Le distanze sono in linea
retta, non distanze pedonali; una proposta geometrica non equivale a una
rettifica dei confini. Per i confini reali serve una revisione umana.
"""
from __future__ import annotations

import csv
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from math import cos, pi
from pathlib import Path
import json
import re

import numpy as np
from scipy.spatial import cKDTree


@dataclass(frozen=True)
class TerritoryIssue:
    territory: int
    severity: str
    category: str
    address: str
    detail: str
    proposal: str
    target_territory: int | None = None


def _norm(value: object) -> str:
    return " ".join(str(value or "").casefold().split())


def _building(value: object) -> str | None:
    match = re.match(r"^\s*(\d+)\s*(?:/|\\)", str(value or ""))
    return str(int(match.group(1))) if match else None


def analyze_territories(payloads: list[dict]) -> list[TerritoryIssue]:
    """Verifica struttura, coerenza geometrica e percorso, senza modificare dati."""
    issues: list[TerritoryIssue] = []
    rows: list[dict] = []
    by_street_base: dict[tuple[str, str], list[tuple[int, dict]]] = defaultdict(list)
    ordinary_loads = sorted(
        sum(int(a.get('families') or 0) for a in (t.get('addresses') or []))
        for t in payloads if not t.get('is_special') and t.get('addresses')
    )
    median_load = ordinary_loads[len(ordinary_loads)//2] if ordinary_loads else 0
    for territory in payloads:
        number = int(territory['number'])
        addresses = territory.get('addresses') or []
        families = sum(int(a.get('families') or 0) for a in addresses)
        if median_load and not territory.get('is_special') and (families < median_load * 0.50 or families > median_load * 1.70):
            issues.append(TerritoryIssue(number, 'BASSA', 'CARICO_FAMIGLIE_SBILANCIATO', '',
                          f'{families} famiglie; mediana territori ordinari {median_load}.',
                          'Verificare il bilanciamento con i confinanti, la raggiungibilità e le eventuali eccezioni.'))
        if not addresses:
            issues.append(TerritoryIssue(number, 'ALTA', 'TERRITORIO_VUOTO', '',
                         'Territorio senza indirizzi.', 'Verificare catalogo e assegnazione.'))
        if int(territory.get('families') or 0) != families:
            issues.append(TerritoryIssue(number, 'ALTA', 'FAMIGLIE_INCOERENTI', '',
                         f'Totale ricalcolato {families}, dichiarato {territory.get("families")}.',
                         'Allineare riepilogo solo dopo verifica dei civici.'))
        if len(addresses) >= 2:
            streets = [_norm(a.get('street')) for a in addresses]
            # Numero di volte in cui una via ricompare dopo essere stata interrotta.
            runs = [street for i,street in enumerate(streets) if i == 0 or street != streets[i-1]]
            repeated = Counter(runs)
            alternating = [s for s,count in repeated.items() if s and count >= 2]
            if alternating:
                examples = ', '.join(alternating[:4])
                issues.append(TerritoryIssue(number, 'BASSA', 'VIE_ALTERNATE_IN_EXCEL', '',
                             f'La sequenza sorgente alterna più volte: {examples}.',
                             'Raggruppare le vie in stampa; controllare il percorso prima di modificare Ordine.'))
        for addr in addresses:
            r = dict(addr)
            r['territory'] = number
            rows.append(r)
            base = _building(addr.get('civic'))
            street = _norm(addr.get('street'))
            if base and street:
                by_street_base[(street, base)].append((number, addr))

    for (street,base), members in by_street_base.items():
        territories = sorted({n for n,_ in members})
        if len(territories) > 1:
            for number in territories:
                sample = next(a.get('full_address', '') for n,a in members if n == number)
                others = ', '.join('T'+str(t).zfill(3) for t in territories if t != number)
                issues.append(TerritoryIssue(number, 'MEDIA', 'SOTTOCIVICI_DIVISI_FRA_TERRITORI', sample,
                             f'Sottocivici {street} {base}/... presenti anche in {others}.',
                             'Verificare scale, portoni e confini: potrebbe essere una suddivisione voluta.'))

    if len(rows) < 2:
        return sorted(issues, key=_sort_issue)
    # Metrica locale per Milano/Italia: coordinate convertite in metri sul piano tangente.
    # Usata solo per segnali di audit, non per calcolare percorsi pedonali.
    coords = np.asarray([[float(a.get('latitude') or 0), float(a.get('longitude') or 0)] for a in rows])
    valid = np.isfinite(coords).all(axis=1) & (abs(coords[:,0]) > 0.01) & (abs(coords[:,1]) > 0.01)
    if not valid.all():
        for i in np.where(~valid)[0]:
            issues.append(TerritoryIssue(rows[i]['territory'], 'ALTA', 'COORDINATA_ASSENTE',
                          str(rows[i].get('full_address') or ''), 'Coordinate assenti o non plausibili.',
                          'Geocodificare e verificare manualmente.'))
    good_idx = np.where(valid)[0]
    if len(good_idx) < 2:
        return sorted(issues, key=_sort_issue)
    sub = coords[good_idx]
    lat0 = np.mean(sub[:,0]) * pi / 180
    xy = np.column_stack(((sub[:,1] - np.mean(sub[:,1])) * 111_195 * cos(lat0),
                          (sub[:,0] - np.mean(sub[:,0])) * 111_195))
    tree = cKDTree(xy)
    loc_territories = np.asarray([rows[k]['territory'] for k in good_idx])
    # Verifica vicini: limita le proposte di spostamento ai chiari satelliti,
    # mai un trasferimento automatico. Salta territori singoli o speciali.
    territory_members: dict[int, list[int]] = defaultdict(list)
    for k,t in enumerate(loc_territories): territory_members[int(t)].append(k)
    candidates_per_t = defaultdict(int)
    for idx,(point,t) in enumerate(zip(xy,loc_territories)):
        t = int(t)
        if len(territory_members[t]) <= 1 or candidates_per_t[t] >= 8:
            continue
        # Nei piccoli dataset si interrogano tutti i vicini.
        count = min(max(20, 1), len(xy))
        distances, indexes = tree.query(point, k=count)
        if np.ndim(distances) == 0:
            continue
        own_candidates = [k for k in territory_members[t] if k != idx]
        own = min(float(np.linalg.norm(point - xy[k])) for k in own_candidates)
        neighbor = next(((float(d), int(loc_territories[k])) for d,k in zip(distances,indexes)
                         if loc_territories[k] != t and d > 0.1), None)
        if own > 280 and neighbor and neighbor[0] < 120 and own > neighbor[0]*3:
            other_dist, other_t = neighbor
            addr = rows[int(good_idx[idx])]
            issues.append(TerritoryIssue(t, 'MEDIA', 'POSSIBILE_SATELLITE_GEOGRAFICO',
                str(addr.get('full_address') or ''),
                f'Indirizzo a circa {own:.0f}m dal civico più vicino del proprio territorio '
                f'e {other_dist:.0f}m da T{other_t:03d} (distanze in linea retta).',
                'Confrontare mappa e rete pedonale; valutare spostamento solo dopo verifica.', other_t))
            candidates_per_t[t] += 1
    # Distanze fra indirizzi successivi: non confondere distanza stradale e rettilinea.
    for territory in payloads:
        number = int(territory['number'])
        members = [r for r in territory.get('addresses', []) if r.get('latitude') is not None and r.get('longitude') is not None]
        members.sort(key=lambda a: int(a.get('sequence') or 0))
        far_jumps = []
        for a,b in zip(members,members[1:]):
            lat = (float(a['latitude']) + float(b['latitude'])) * pi / 360
            d = np.hypot((float(a['latitude']) - float(b['latitude']))*111195,
                         (float(a['longitude']) - float(b['longitude']))*111195*cos(lat))
            if d > 850:
                far_jumps.append((a.get('full_address',''), b.get('full_address',''), d))
        if far_jumps:
            a,b,d = max(far_jumps, key=lambda i:i[2])
            issues.append(TerritoryIssue(number, 'BASSA', 'SALTO_NEL_PERCORSO', str(a),
                          f'Salto di circa {d:.0f}m in linea retta verso {b}; {len(far_jumps)} salti oltre 850m.',
                          'Controllare l’ordine di percorrenza sulla mappa, non riordinare automaticamente.'))
    return sorted(issues, key=_sort_issue)


def _sort_issue(issue: TerritoryIssue):
    return ({'ALTA':0,'MEDIA':1,'BASSA':2}.get(issue.severity, 3),issue.territory,issue.category,issue.address)


def write_audit_reports(output: Path, payloads: list[dict], issues: list[TerritoryIssue]) -> None:
    folder = output/'REPORT'
    folder.mkdir(parents=True, exist_ok=True)
    counts = Counter(issue.severity for issue in issues)
    all_territories = sorted(int(p['number']) for p in payloads)
    assessed = {i.territory for i in issues}
    with (folder/'AUDIT_TERRITORI.txt').open('w', encoding='utf-8') as f:
        f.write('AUDIT STRUTTURALE TERRITORI — NON MODIFICA I DATI\n')
        f.write('=================================================\n\n')
        f.write(f'Territori verificati: {len(all_territories)}\n')
        f.write(f'Segnalazioni alte/medie/basse: {counts["ALTA"]}/{counts["MEDIA"]}/{counts["BASSA"]}\n')
        f.write(f'Territori con almeno un rilievo: {len(assessed)}\n\n')
        f.write('ATTENZIONE: segnalazioni geometriche basate su distanze in linea retta, NON su percorsi pedonali.\n')
        f.write('NESSUNA modifica ai confini o ai civici viene applicata automaticamente.\n\n')
        for i in issues:
            f.write(f'[T{i.territory:03d}] [{i.severity}] [{i.category}] {i.address}\n')
            f.write(f'  RISCONTRO: {i.detail}\n  PROPOSTA: {i.proposal}\n\n')
    with (folder/'AUDIT_TERRITORI.csv').open('w', newline='', encoding='utf-8-sig') as f:
        writer = csv.writer(f, delimiter=';')
        writer.writerow(['Territorio','Gravità','Categoria','Indirizzo','Riscontro','Proposta','Territorio candidato'])
        for i in issues:
            writer.writerow([i.territory,i.severity,i.category,i.address,i.detail,i.proposal,i.target_territory or ''])
    review_changes = [{**asdict(i),'approved': False,'apply_automatically':False} for i in issues]
    (folder/'PROPOSTE_REVISIONE.json').write_text(json.dumps({
        'format':'LMT-TERRITORY-AUDIT/1','review_required':True,'auto_apply':False,
        'source_territories': len(all_territories),'issues':review_changes,
    },ensure_ascii=False,indent=2),encoding='utf-8')
