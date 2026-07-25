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
        str(row["source_key"]): (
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
    keys = [str(row["source_key"]) for row in records]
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
    all_records = [record for territory in territory_rows for record in territory["addresses"]]
    points = _project(all_records)

    edge_lines: list[str] = []
    point_nodes: list[str] = []
    label_nodes: list[str] = []
    selector_options: list[str] = ["<option value='all'>Tutti i territori</option>"]
    metadata: list[dict[str, Any]] = []

    for territory in territory_rows:
        number = int(territory["number"])
        color = _color(number)
        records = territory["addresses"]
        selector_options.append(f"<option value='{number}'>Territorio {number:03d}</option>")
        keys = [str(row["source_key"]) for row in records]
        for left, right in sorted(_mesh_edges(records, points)):
            x1, y1 = points[left]
            x2, y2 = points[right]
            edge_lines.append(
                f"<line class='mesh territory-{number}' data-territory='{number}' "
                f"x1='{x1:.3f}' y1='{y1:.3f}' x2='{x2:.3f}' y2='{y2:.3f}' "
                f"stroke='{color}' />"
            )
        if keys:
            cx = sum(points[key][0] for key in keys) / len(keys)
            cy = sum(points[key][1] for key in keys) / len(keys)
            label_nodes.append(
                f"<text class='territory-label territory-{number}' data-territory='{number}' "
                f"x='{cx:.3f}' y='{cy:.3f}'>{number}</text>"
            )
        for record in records:
            key = str(record["source_key"])
            x, y = points[key]
            address = html.escape(str(record["full_address"]))
            zone = html.escape(str(record.get("zone") or ""))
            families = int(record.get("families") or 0)
            tooltip = html.escape(
                f"Territorio {number:03d} · {record.get('sequence', '')}. {record['full_address']} · "
                f"{families} famiglie · {record.get('zone') or ''}"
            )
            point_nodes.append(
                f"<circle class='address-point territory-{number}' data-territory='{number}' "
                f"data-key='{html.escape(key)}' cx='{x:.3f}' cy='{y:.3f}' r='5.2' "
                f"fill='{color}' tabindex='0'><title>{tooltip}</title></circle>"
            )
            metadata.append(
                {
                    "key": key,
                    "territory": number,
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
    return f"""<!doctype html>
<html lang='it'>
<head>
<meta charset='utf-8'>
<meta name='viewport' content='width=device-width,initial-scale=1'>
<title>{html.escape(title)}</title>
<style>
:root {{ color-scheme: light; font-family: system-ui,-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif; }}
* {{ box-sizing: border-box; }}
html,body {{ width:100%; height:100%; margin:0; overflow:hidden; background:#f8fafc; color:#111827; }}
#layout {{ display:grid; grid-template-columns:minmax(260px,340px) 1fr; width:100%; height:100%; }}
#panel {{ padding:16px; background:#fff; border-right:1px solid #dbe3ed; overflow:auto; }}
#panel h1 {{ font-size:1.15rem; margin:0 0 6px; }}
#panel p {{ color:#475569; font-size:.88rem; line-height:1.45; }}
.controls {{ display:grid; gap:9px; margin:16px 0; }}
label {{ display:grid; gap:4px; font-weight:650; font-size:.85rem; }}
select,input,button {{ width:100%; padding:9px; font:inherit; border:1px solid #94a3b8; border-radius:7px; background:#fff; }}
button {{ cursor:pointer; background:#0f3d63; color:#fff; border:0; }}
#info {{ padding:11px; background:#f1f5f9; border-radius:8px; min-height:88px; font-size:.9rem; line-height:1.45; white-space:pre-line; }}
#canvas {{ width:100%; height:100%; cursor:grab; touch-action:none; }}
#canvas.dragging {{ cursor:grabbing; }}
.mesh {{ stroke-width:1.7; stroke-opacity:.34; vector-effect:non-scaling-stroke; }}
.address-point {{ stroke:#fff; stroke-width:1.5; vector-effect:non-scaling-stroke; cursor:pointer; }}
.address-point:hover,.address-point:focus {{ stroke:#111827; stroke-width:2.5; outline:none; }}
.territory-label {{ text-anchor:middle; dominant-baseline:central; font-size:18px; font-weight:800; fill:#111827; paint-order:stroke; stroke:#fff; stroke-width:4px; pointer-events:none; }}
.hidden {{ display:none; }}
.legend {{ font-size:.78rem; color:#64748b; }}
@media (max-width:760px) {{
  #layout {{ grid-template-columns:1fr; grid-template-rows:auto 1fr; }}
  #panel {{ border-right:0; border-bottom:1px solid #dbe3ed; padding:10px; max-height:42vh; }}
  #panel h1 {{ font-size:1rem; }}
  #panel p {{ margin:4px 0; }}
  .controls {{ grid-template-columns:1fr 1fr; margin:8px 0; }}
}}
</style>
</head>
<body>
<div id='layout'>
<aside id='panel'>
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
<script>
const data={safe_payload};
const svg=document.getElementById('canvas');
const viewport=document.getElementById('viewport');
const filter=document.getElementById('territory-filter');
const search=document.getElementById('search');
const info=document.getElementById('info');
let transform={{x:0,y:0,scale:1}};
let drag=null;
function applyTransform(){{viewport.setAttribute('transform',`translate(${{transform.x}} ${{transform.y}}) scale(${{transform.scale}})`);}}
function resetView(){{transform={{x:0,y:0,scale:1}};applyTransform();}}
document.getElementById('reset').addEventListener('click',resetView);
svg.addEventListener('wheel',event=>{{event.preventDefault();const factor=event.deltaY<0?1.13:0.885;const next=Math.min(12,Math.max(.55,transform.scale*factor));const rect=svg.getBoundingClientRect();const px=(event.clientX-rect.left)/rect.width*1500;const py=(event.clientY-rect.top)/rect.height*1000;transform.x=px-(px-transform.x)*(next/transform.scale);transform.y=py-(py-transform.y)*(next/transform.scale);transform.scale=next;applyTransform();}},{{passive:false}});
svg.addEventListener('pointerdown',event=>{{drag={{x:event.clientX,y:event.clientY,tx:transform.x,ty:transform.y}};svg.setPointerCapture(event.pointerId);svg.classList.add('dragging');}});
svg.addEventListener('pointermove',event=>{{if(!drag)return;const rect=svg.getBoundingClientRect();transform.x=drag.tx+(event.clientX-drag.x)/rect.width*1500;transform.y=drag.ty+(event.clientY-drag.y)/rect.height*1000;applyTransform();}});
svg.addEventListener('pointerup',()=>{{drag=null;svg.classList.remove('dragging');}});
function applyFilters(){{const territory=filter.value;const term=search.value.trim().toLocaleLowerCase('it');document.querySelectorAll('[data-territory]').forEach(node=>{{const same=territory==='all'||node.dataset.territory===territory;let matches=true;if(term&&node.classList.contains('address-point')){{const row=data.find(item=>item.key===node.dataset.key);matches=(row.address+' '+row.zone+' '+row.territory).toLocaleLowerCase('it').includes(term);}}node.classList.toggle('hidden',!(same&&matches));}});}}
filter.addEventListener('change',applyFilters);search.addEventListener('input',applyFilters);
document.querySelectorAll('.address-point').forEach(node=>{{function show(){{const row=data.find(item=>item.key===node.dataset.key);info.textContent=`Territorio ${{String(row.territory).padStart(3,'0')}}\n${{row.sequence}}. ${{row.address}}\n${{row.families}} famiglie · ${{row.zone||'Zona non indicata'}}`;}}node.addEventListener('click',show);node.addEventListener('focus',show);}});
applyTransform();
</script>
</body>
</html>"""


def write_mesh_maps(territories: list[dict[str, Any]], output_dir: Path) -> tuple[Path, dict[int, Path]]:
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
    individual: dict[int, Path] = {}
    maps_dir = output_dir / "territori" / "mappe"
    maps_dir.mkdir(parents=True, exist_ok=True)
    for territory in territories:
        number = int(territory["number"])
        path = maps_dir / f"territorio_{number:03d}.html"
        path.write_text(
            build_mesh_map_html(
                [territory],
                title=f"Territorio {number:03d}",
                subtitle=f"{territory.get('families', 0)} famiglie · {len(territory['addresses'])} indirizzi.",
            ),
            encoding="utf-8",
        )
        individual[number] = path
    return global_path, individual
