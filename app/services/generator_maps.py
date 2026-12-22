from __future__ import annotations

import html
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable


def _color(number: int) -> str:
    # Golden-angle palette: deterministic and readable on light background.
    hue = (number * 137.50776405) % 360
    return f"hsl({hue:.1f} 68% 47%)"


def _project(records: list[dict[str, Any]]) -> dict[str, tuple[float, float]]:
    if not records:
        return {}
    mean_lat = sum(float(row["latitude"]) for row in records) / len(records)
    cos_lat = max(math.cos(math.radians(mean_lat)), 1e-6)
    raw = {
        str(row.get("_map_key") or row["source_key"]): (
            float(row["longitude"]) * cos_lat,
            -float(row["latitude"]),
        )
        for row in records
    }
    xs = [point[0] for point in raw.values()]
    ys = [point[1] for point in raw.values()]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    span_x = max(max_x - min_x, 1e-9)
    span_y = max(max_y - min_y, 1e-9)
    pad = 50.0
    width = 1500.0
    height = 1000.0
    usable_w = width - 2 * pad
    usable_h = height - 2 * pad
    scale = min(usable_w / span_x, usable_h / span_y)
    offset_x = pad + (usable_w - span_x * scale) / 2
    offset_y = pad + (usable_h - span_y * scale) / 2
    return {
        key: ((x - min_x) * scale + offset_x, (y - min_y) * scale + offset_y)
        for key, (x, y) in raw.items()
    }


def _distance(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _mesh_edges(records: list[dict[str, Any]], points: dict[str, tuple[float, float]]) -> set[tuple[str, str]]:
    keys = [str(row.get("_map_key") or row["source_key"]) for row in records]
    if len(keys) < 2:
        return set()
    edges: set[tuple[str, str]] = set()

    # Minimum spanning tree: every address remains connected to its territory.
    connected = {keys[0]}
    remaining = set(keys[1:])
    while remaining:
        best: tuple[float, str, str] | None = None
        for left in connected:
            for right in remaining:
                candidate = (_distance(points[left], points[right]), left, right)
                if best is None or candidate < best:
                    best = candidate
        assert best is not None
        _, left, right = best
        edges.add(tuple(sorted((left, right))))
        connected.add(right)
        remaining.remove(right)

    # Two nearest neighbours add the requested mesh visual without inventing routes.
    for key in keys:
        nearest = sorted(
            ((_distance(points[key], points[other]), other) for other in keys if other != key),
            key=lambda item: (item[0], item[1]),
        )[:2]
        for _, other in nearest:
            edges.add(tuple(sorted((key, other))))
    return edges


def build_mesh_map_html(
    territories: Iterable[dict[str, Any]],
    *,
    title: str,
    subtitle: str,
) -> str:
    territory_rows = list(territories)
    all_records: list[dict[str, Any]] = []
    for territory in territory_rows:
        book = str(territory.get("book") or "ordinary")
        number = int(territory["number"])
        for record in territory["addresses"]:
            cloned = dict(record)
            cloned["_map_key"] = f"{book}:{number}:{record['source_key']}"
            all_records.append(cloned)
    points = _project(all_records)

    edge_lines: list[str] = []
    point_nodes: list[str] = []
    label_nodes: list[str] = []
    selector_options: list[str] = ["<option value='all'>Tutti i territori</option>"]
    metadata: list[dict[str, Any]] = []

    for territory in territory_rows:
        number = int(territory["number"])
        book = str(territory.get("book") or "ordinary")
        book_label = "Commerciale" if book == "commercial" else "Ordinario"
        token = f"{book}-{number}"
        color = _color(number + (10000 if book == "commercial" else 0))
        records = []
        for source in territory["addresses"]:
            record = dict(source)
            record["_map_key"] = f"{book}:{number}:{source['source_key']}"
            records.append(record)
        selector_options.append(f"<option value='{token}'>{book_label} {number:03d}</option>")
        keys = [str(row["_map_key"]) for row in records]
        for left, right in sorted(_mesh_edges(records, points)):
            x1, y1 = points[left]
            x2, y2 = points[right]
            edge_lines.append(
                f"<line class='mesh territory-{token}' data-territory='{token}' "
                f"x1='{x1:.3f}' y1='{y1:.3f}' x2='{x2:.3f}' y2='{y2:.3f}' "
                f"stroke='{color}' />"
            )
        if keys:
            cx = sum(points[key][0] for key in keys) / len(keys)
            cy = sum(points[key][1] for key in keys) / len(keys)
            label_nodes.append(
                f"<text class='territory-label territory-{token}' data-territory='{token}' "
                f"x='{cx:.3f}' y='{cy:.3f}'>{'C' if book == 'commercial' else ''}{number}</text>"
            )
        for record in records:
            key = str(record["_map_key"])
            x, y = points[key]
            address = html.escape(str(record["full_address"]))
            zone = html.escape(str(record.get("zone") or ""))
            families = int(record.get("families") or 0)
            tooltip = html.escape(
                f"{book_label} {number:03d} · {record.get('sequence', '')}. {record['full_address']} · "
                f"{families} famiglie · {record.get('zone') or ''}"
            )
            point_nodes.append(
                f"<circle class='address-point territory-{token}' data-territory='{token}' "
                f"data-key='{html.escape(key)}' cx='{x:.3f}' cy='{y:.3f}' r='5.2' "
                f"fill='{color}' tabindex='0'><title>{tooltip}</title></circle>"
            )
            metadata.append(
                {
                    "key": key,
                    "territory": number,
                    "book": book,
                    "book_label": book_label,
                    "token": token,
                    "sequence": record.get("sequence"),
                    "address": str(record["full_address"]),
                    "zone": str(record.get("zone") or ""),
                    "families": families,
                    "x": x,
                    "y": y,
                    "color": color,
                }
            )

    safe_payload = json.dumps(metadata, ensure_ascii=False).replace("</", "<\\/")
    options = "".join(selector_options)
    safe_template_payload = html.escape(safe_payload)
    return f"""<!doctype html>
<html lang='it'>
<head>
<meta charset='utf-8'>
<meta name='viewport' content='width=device-width,initial-scale=1'>
<title>{html.escape(title)}</title>
<link rel='stylesheet' href='/static/map-viewer.css'>
<script src='/static/map-viewer.js' defer></script>
</head>
<body>
<div id='layout'>
<aside id='panel'>
<a class='back-link' href='/generator'>← Torna a LMT</a>
<h1>{html.escape(title)}</h1>
<p>{html.escape(subtitle)}</p>
<div class='controls'>
<label>Territorio<select id='territory-filter'>{options}</select></label>
<label>Cerca indirizzo<input id='search' type='search' placeholder='Via, civico o zona'></label>
<button id='reset' type='button'>Ripristina vista</button>
</div>
<div id='info'>Seleziona un pallino. Le linee formano una mesh grafica interna al territorio e non rappresentano un percorso stradale.</div>
<p class='legend'>Mappa autonoma: nessuna tile, CDN, font o richiesta verso Internet.</p>
</aside>
<svg id='canvas' viewBox='0 0 1500 1000' role='img' aria-label='{html.escape(title)}'>
<rect width='1500' height='1000' fill='#f8fafc'/>
<g id='viewport'>
<g id='edges'>{''.join(edge_lines)}</g>
<g id='labels'>{''.join(label_nodes)}</g>
<g id='points'>{''.join(point_nodes)}</g>
</g>
</svg>
</div>
<template id='map-data'>{safe_template_payload}</template>
</body>
</html>"""


def write_mesh_maps(territories: list[dict[str, Any]], output_dir: Path) -> tuple[Path, dict[str, Path]]:
    output_dir.mkdir(parents=True, exist_ok=True)
    global_path = output_dir / "mappa_generale_mesh.html"
    global_path.write_text(
        build_mesh_map_html(
            territories,
            title="Mappa generale dei territori",
            subtitle="Pallini per indirizzo, colore per territorio e mesh grafica interna.",
        ),
        encoding="utf-8",
    )
    individual: dict[str, Path] = {}
    maps_dir = output_dir / "territori" / "mappe"
    maps_dir.mkdir(parents=True, exist_ok=True)
    for territory in territories:
        number = int(territory["number"])
        book = str(territory.get("book") or "ordinary")
        book_label = "Commerciale" if book == "commercial" else "Ordinario"
        token = f"{book}-{number}"
        path = maps_dir / f"territorio_{book}_{number:03d}.html"
        path.write_text(
            build_mesh_map_html(
                [territory],
                title=f"Territorio {book_label.lower()} {number:03d}",
                subtitle=f"{territory.get('families', 0)} famiglie · {len(territory['addresses'])} indirizzi.",
            ),
            encoding="utf-8",
        )
        individual[token] = path
    return global_path, individual
