from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
import math
from pathlib import Path
import re
import time
from typing import BinaryIO, Iterable
from urllib.parse import parse_qs, urlparse

import requests
from PIL import ExifTags, Image
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.lib.utils import ImageReader
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Territory
from app.services.audit import record_audit
from app.services.territory_history import capture_territories, record_reversible_operation
from app.tenancy import tenant_data_root_for_session

CARD_WIDTH_MM = 145.0
CARD_HEIGHT_MM = 95.0
CARD_PAGE_SIZE = (CARD_WIDTH_MM * mm, CARD_HEIGHT_MM * mm)
MAP_PROVIDER = "openstreetmap"
OSM_TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
OSM_TILE_CACHE_SECONDS = 7 * 24 * 60 * 60
OSM_ATTRIBUTION = "© OpenStreetMap contributors"
MIN_ZOOM = 12
MAX_ZOOM = 20
DEFAULT_ZOOM = 17
_VIEWPORT_PX = (1160, 760)


@dataclass(frozen=True)
class MapLayout:
    mode: str
    provider: str
    center_latitude: float
    center_longitude: float
    zoom: int
    width_mm: float = CARD_WIDTH_MM
    height_mm: float = CARD_HEIGHT_MM
    is_fallback: bool = False

    def as_dict(self) -> dict:
        return {
            "mode": self.mode,
            "provider": self.provider,
            "center_latitude": self.center_latitude,
            "center_longitude": self.center_longitude,
            "zoom": self.zoom,
            "width_mm": self.width_mm,
            "height_mm": self.height_mm,
        }


def _valid_lat(value: float) -> float:
    return max(-85.05112878, min(85.05112878, float(value)))


def _valid_lon(value: float) -> float:
    value = float(value)
    while value < -180:
        value += 360
    while value > 180:
        value -= 360
    return value


def _world_xy(lat: float, lon: float, zoom: int) -> tuple[float, float]:
    lat = _valid_lat(lat)
    lon = _valid_lon(lon)
    scale = 256.0 * (2**zoom)
    x = (lon + 180.0) / 360.0 * scale
    sin_lat = math.sin(math.radians(lat))
    y = (0.5 - math.log((1 + sin_lat) / (1 - sin_lat)) / (4 * math.pi)) * scale
    return x, y


def _latlon_from_world(x: float, y: float, zoom: int) -> tuple[float, float]:
    scale = 256.0 * (2**zoom)
    lon = x / scale * 360.0 - 180.0
    n = math.pi - (2.0 * math.pi * y / scale)
    lat = math.degrees(math.atan(math.sinh(n)))
    return _valid_lat(lat), _valid_lon(lon)


def _coordinate_points(territory: Territory) -> list[tuple[float, float]]:
    points: list[tuple[float, float]] = []
    for row in territory.addresses:
        if row.latitude is None or row.longitude is None:
            continue
        lat = float(row.latitude)
        lon = float(row.longitude)
        if -85.05112878 <= lat <= 85.05112878 and -180 <= lon <= 180:
            points.append((lat, lon))
    for lat, lon in ((territory.map_center_latitude, territory.map_center_longitude),
                     (territory.start_latitude, territory.start_longitude)):
        if not points and lat is not None and lon is not None and -85.05112878 <= lat <= 85.05112878 and -180 <= lon <= 180:
            points.append((float(lat), float(lon)))
    return points


def auto_map_layout(territory: Territory) -> MapLayout:
    points = _coordinate_points(territory)
    if not points:
        # Centro Milano come fallback neutro per non produrre configurazioni invalide.
        return MapLayout("auto", MAP_PROVIDER, 45.4642, 9.1900, 14, is_fallback=True)
    if len(points) == 1:
        lat, lon = points[0]
        return MapLayout("auto", MAP_PROVIDER, lat, lon, DEFAULT_ZOOM)

    viewport_w, viewport_h = _VIEWPORT_PX
    chosen_zoom = MIN_ZOOM
    center_lat = sum(p[0] for p in points) / len(points)
    center_lon = sum(p[1] for p in points) / len(points)
    for zoom in range(MAX_ZOOM, MIN_ZOOM - 1, -1):
        projected = [_world_xy(lat, lon, zoom) for lat, lon in points]
        min_x = min(p[0] for p in projected)
        max_x = max(p[0] for p in projected)
        min_y = min(p[1] for p in projected)
        max_y = max(p[1] for p in projected)
        # 12% di margine per non tagliare i civici al bordo della scheda.
        if (max_x - min_x) <= viewport_w * 0.76 and (max_y - min_y) <= viewport_h * 0.76:
            chosen_zoom = zoom
            center_lat, center_lon = _latlon_from_world((min_x + max_x) / 2, (min_y + max_y) / 2, zoom)
            break
    return MapLayout("auto", MAP_PROVIDER, center_lat, center_lon, chosen_zoom)


def effective_map_layout(territory: Territory) -> MapLayout:
    config = dict((territory.manual_overrides or {}).get("map_layout") or {})
    if config.get("mode") == "manual":
        try:
            lat = float(config["center_latitude"])
            lon = float(config["center_longitude"])
            zoom = int(config["zoom"])
            if MIN_ZOOM <= zoom <= MAX_ZOOM and math.isfinite(lat) and math.isfinite(lon):
                return MapLayout("manual", MAP_PROVIDER, _valid_lat(lat), _valid_lon(lon), zoom)
        except (KeyError, TypeError, ValueError):
            pass
    return auto_map_layout(territory)


def save_manual_map_layout(
    db: Session,
    territory_id: str,
    *,
    center_latitude: float,
    center_longitude: float,
    zoom: int,
    actor_user_id: str | None,
) -> Territory:
    territory = db.get(Territory, territory_id)
    if not territory:
        raise ValueError("Territorio non trovato.")
    if not (-85.05112878 <= float(center_latitude) <= 85.05112878):
        raise ValueError("Latitudine non valida per OpenStreetMap.")
    if not (-180 <= float(center_longitude) <= 180):
        raise ValueError("Longitudine non valida.")
    if not (MIN_ZOOM <= int(zoom) <= MAX_ZOOM):
        raise ValueError(f"Zoom non valido: usa un valore tra {MIN_ZOOM} e {MAX_ZOOM}.")
    before_history = capture_territories(db, [territory.id], include_addresses=True)
    overrides = dict(territory.manual_overrides or {})
    before = overrides.get("map_layout")
    layout = MapLayout(
        "manual",
        MAP_PROVIDER,
        float(center_latitude),
        float(center_longitude),
        int(zoom),
    )
    overrides["map_layout"] = layout.as_dict()
    territory.manual_overrides = overrides
    territory.map_center_latitude = layout.center_latitude
    territory.map_center_longitude = layout.center_longitude
    record_audit(
        db,
        actor_user_id=actor_user_id,
        action="territory.map_layout.manual",
        entity_type="territory",
        entity_id=territory.id,
        payload={"before": before, "after": layout.as_dict()},
    )
    after_history = capture_territories(db, [territory.id], include_addresses=True)
    record_reversible_operation(
        db, root_territory_id=territory.id, label="Inquadratura mappa manuale",
        before=before_history, after=after_history, actor_user_id=actor_user_id,
    )
    db.commit()
    return territory


def save_auto_map_layout(db: Session, territory_id: str, *, actor_user_id: str | None) -> Territory:
    territory = db.get(Territory, territory_id)
    if not territory:
        raise ValueError("Territorio non trovato.")
    before_history = capture_territories(db, [territory.id], include_addresses=True)
    layout = auto_map_layout(territory)
    overrides = dict(territory.manual_overrides or {})
    before = overrides.get("map_layout")
    overrides["map_layout"] = {"mode": "auto", "provider": MAP_PROVIDER}
    territory.manual_overrides = overrides
    territory.map_center_latitude = layout.center_latitude
    territory.map_center_longitude = layout.center_longitude
    record_audit(
        db,
        actor_user_id=actor_user_id,
        action="territory.map_layout.auto",
        entity_type="territory",
        entity_id=territory.id,
        payload={"before": before, "effective": layout.as_dict()},
    )
    after_history = capture_territories(db, [territory.id], include_addresses=True)
    record_reversible_operation(
        db, root_territory_id=territory.id, label="Inquadratura mappa automatica",
        before=before_history, after=after_history, actor_user_id=actor_user_id,
    )
    db.commit()
    return territory


def openstreetmap_url(layout: MapLayout) -> str:
    return (
        "https://www.openstreetmap.org/"
        f"#map={layout.zoom}/{layout.center_latitude:.7f}/{layout.center_longitude:.7f}"
    )


def _tile_range(layout: MapLayout, viewport_w: int, viewport_h: int):
    cx, cy = _world_xy(layout.center_latitude, layout.center_longitude, layout.zoom)
    left = cx - viewport_w / 2
    top = cy - viewport_h / 2
    right = cx + viewport_w / 2
    bottom = cy + viewport_h / 2
    return left, top, right, bottom



def parse_openstreetmap_url(value: str) -> MapLayout:
    clean = (value or "").strip()
    if not clean:
        raise ValueError("Incolla un URL OpenStreetMap.")
    parsed = urlparse(clean)
    if parsed.scheme != "https" or (parsed.hostname or "").casefold() not in {"openstreetmap.org", "www.openstreetmap.org"}:
        raise ValueError("L'URL deve appartenere a openstreetmap.org e usare HTTPS.")
    fragment = parsed.fragment or ""
    match = re.search(r"(?:^|&)map=(\d{1,2})/(-?\d+(?:\.\d+)?)/(-?\d+(?:\.\d+)?)", fragment)
    if match:
        zoom, lat, lon = int(match.group(1)), float(match.group(2)), float(match.group(3))
    else:
        query = parse_qs(parsed.query)
        try:
            lat = float((query.get("mlat") or query.get("lat") or [None])[0])
            lon = float((query.get("mlon") or query.get("lon") or [None])[0])
        except (TypeError, ValueError) as exc:
            raise ValueError("L'URL OpenStreetMap non contiene coordinate riconoscibili.") from exc
        zoom = DEFAULT_ZOOM
    if not (-85.05112878 <= lat <= 85.05112878 and -180 <= lon <= 180):
        raise ValueError("Coordinate fuori dall'intervallo supportato da OpenStreetMap.")
    return MapLayout("manual", MAP_PROVIDER, lat, lon, max(MIN_ZOOM, min(MAX_ZOOM, zoom)))


def save_map_layout_from_osm_url(db: Session, territory_id: str, *, url: str, actor_user_id: str | None) -> Territory:
    layout = parse_openstreetmap_url(url)
    return save_manual_map_layout(
        db, territory_id,
        center_latitude=layout.center_latitude,
        center_longitude=layout.center_longitude,
        zoom=layout.zoom,
        actor_user_id=actor_user_id,
    )


def _gps_from_exif(image: Image.Image) -> tuple[float, float] | None:
    try:
        exif = image.getexif()
    except Exception:
        return None
    if not exif:
        return None
    gps_raw = None
    for key, value in exif.items():
        if ExifTags.TAGS.get(key) == "GPSInfo":
            gps_raw = value
            break
    if not gps_raw:
        return None
    try:
        gps = {ExifTags.GPSTAGS.get(k, k): v for k, v in gps_raw.items()}
    except AttributeError:
        return None

    def dms(values) -> float:
        parts = [float(v) for v in values]
        return parts[0] + parts[1] / 60.0 + parts[2] / 3600.0

    try:
        lat = dms(gps["GPSLatitude"])
        lon = dms(gps["GPSLongitude"])
        if str(gps.get("GPSLatitudeRef", "N")).upper().startswith("S"):
            lat = -lat
        if str(gps.get("GPSLongitudeRef", "E")).upper().startswith("W"):
            lon = -lon
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return None
    if -85.05112878 <= lat <= 85.05112878 and -180 <= lon <= 180:
        return lat, lon
    return None



def _location_from_image_text_metadata(image: Image.Image) -> tuple[float, float, int | None] | None:
    values: list[str] = []
    for value in (image.info or {}).values():
        if isinstance(value, str) and value.strip():
            values.append(value.strip())
    for value in values:
        if "openstreetmap.org" in value:
            try:
                layout = parse_openstreetmap_url(value)
                return layout.center_latitude, layout.center_longitude, layout.zoom
            except ValueError:
                pass
        match = re.search(
            r"(?<!\d)(-?\d{1,2}(?:\.\d+)?)\s*[,; ]\s*(-?\d{1,3}(?:\.\d+)?)(?!\d)",
            value,
        )
        if match:
            lat = float(match.group(1)); lon = float(match.group(2))
            if -85.05112878 <= lat <= 85.05112878 and -180 <= lon <= 180:
                return lat, lon, None
    return None


def save_map_reference_image(
    db: Session,
    territory_id: str,
    *,
    source: BinaryIO,
    original_name: str,
    actor_user_id: str | None,
) -> dict:
    territory = db.get(Territory, territory_id)
    if not territory:
        raise ValueError("Territorio non trovato.")
    settings = get_settings()
    payload = source.read(settings.catalog_single_media_max_bytes + 1)
    if len(payload) > settings.catalog_single_media_max_bytes:
        raise ValueError("Immagine troppo grande.")
    try:
        image = Image.open(BytesIO(payload))
    except Exception as exc:
        raise ValueError("Il file non è un'immagine valida.") from exc
    # Controlla le dimensioni prima di decomprimere i pixel: evita che un file
    # compresso molto piccolo possa forzare un'allocazione enorme in memoria.
    if image.width * image.height > 40_000_000:
        raise ValueError("Immagine troppo grande in pixel.")
    try:
        image.load()
    except Exception as exc:
        raise ValueError("Impossibile decodificare l'immagine.") from exc
    detected = _gps_from_exif(image)
    text_detected = _location_from_image_text_metadata(image)
    image = image.convert("RGB")
    root = tenant_data_root_for_session(db) / "map_references"
    root.mkdir(parents=True, exist_ok=True)
    filename = f"{territory.id}.jpg"
    path = (root / filename).resolve()
    image.save(path, "JPEG", quality=92, optimize=True)
    overrides = dict(territory.manual_overrides or {})
    previous = overrides.get("map_reference")
    info = {
        "path": f"map_references/{filename}",
        "original_name": Path(original_name or "mappa.jpg").name[:200],
        "width": image.width,
        "height": image.height,
    }
    if detected:
        info["detected_latitude"] = detected[0]
        info["detected_longitude"] = detected[1]
        info["detected_source"] = "exif_gps"
    elif text_detected:
        info["detected_latitude"] = text_detected[0]
        info["detected_longitude"] = text_detected[1]
        if text_detected[2] is not None:
            info["detected_zoom"] = int(text_detected[2])
        info["detected_source"] = "image_metadata"
    overrides["map_reference"] = info
    territory.manual_overrides = overrides
    record_audit(
        db, actor_user_id=actor_user_id, action="territory.map_reference.replace",
        entity_type="territory", entity_id=territory.id,
        payload={"before": previous, "after": {k: v for k, v in info.items() if k != "path"}},
    )
    db.commit()
    return info


def map_reference_info(territory: Territory) -> dict | None:
    value = (territory.manual_overrides or {}).get("map_reference")
    return dict(value) if isinstance(value, dict) and value.get("path") else None


def map_reference_path(territory: Territory, db: Session | None = None) -> Path | None:
    info = map_reference_info(territory)
    if not info:
        return None
    tenant_root = tenant_data_root_for_session(db).resolve()
    raw = Path(str(info["path"]))
    path = (raw if raw.is_absolute() else tenant_root / raw).resolve()
    root = (tenant_root / "map_references").resolve()
    try:
        path.relative_to(root)
    except ValueError:
        return None
    return path if path.is_file() else None




def remove_map_reference_image(
    db: Session,
    territory_id: str,
    *,
    actor_user_id: str | None,
) -> bool:
    territory = db.get(Territory, territory_id)
    if not territory:
        raise ValueError("Territorio non trovato.")
    previous = map_reference_info(territory)
    if not previous:
        return False
    path = map_reference_path(territory, db)
    overrides = dict(territory.manual_overrides or {})
    overrides.pop("map_reference", None)
    territory.manual_overrides = overrides
    record_audit(
        db, actor_user_id=actor_user_id, action="territory.map_reference.remove",
        entity_type="territory", entity_id=territory.id,
        payload={"before": {k: v for k, v in previous.items() if k != "path"}},
    )
    db.commit()
    if path is not None:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            # La rimozione logica è già riuscita; un file orfano non deve
            # rendere fallita l'operazione utente.
            pass
    return True


def _cached_tile(
    *,
    z: int,
    x: int,
    y: int,
    client: requests.Session,
    headers: dict[str, str],
    timeout_seconds: float,
    cache_root: Path | None,
) -> bytes:
    cache_path = None
    if cache_root is not None:
        cache_path = Path(cache_root) / str(z) / str(x) / f"{y}.png"
        try:
            if cache_path.is_file() and (time.time() - cache_path.stat().st_mtime) < OSM_TILE_CACHE_SECONDS:
                return cache_path.read_bytes()
        except OSError:
            pass
    url = OSM_TILE_URL.format(z=z, x=x, y=y)
    response = client.get(url, headers=headers, timeout=timeout_seconds)
    response.raise_for_status()
    content = response.content
    if not content.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Risposta tile OpenStreetMap non valida.")
    if cache_path is not None:
        try:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_bytes(content)
        except OSError:
            pass
    return content


def render_front_map_pdf(
    territory: Territory,
    *,
    timeout_seconds: float = 6.0,
    session: requests.Session | None = None,
    cache_root: Path | None = None,
) -> bytes:
    """Genera il fronte 145×95 mm usando tile OpenStreetMap live.

    La funzione effettua poche richieste tile per una singola scheda e mantiene
    l'attribuzione OSM visibile sul PDF. Se il server è offline, il chiamante
    riceve un ValueError esplicito e può usare la preview HTML/stampa browser.
    """
    layout = effective_map_layout(territory)
    viewport_w, viewport_h = _VIEWPORT_PX
    left, top, right, bottom = _tile_range(layout, viewport_w, viewport_h)
    tile_min_x = math.floor(left / 256)
    tile_max_x = math.floor((right - 1) / 256)
    tile_min_y = math.floor(top / 256)
    tile_max_y = math.floor((bottom - 1) / 256)
    n = 2**layout.zoom

    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=CARD_PAGE_SIZE, pageCompression=1)
    page_w, page_h = CARD_PAGE_SIZE
    owns_session = session is None
    client = session or requests.Session()
    headers = {"User-Agent": "LMT-LibroMastroTerritori/0.15.1 (+https://github.com/CosmoUniverso/lmt-libro-mastro-territori)"}
    px_to_pt_x = page_w / viewport_w
    px_to_pt_y = page_h / viewport_h
    try:
        for tx in range(tile_min_x, tile_max_x + 1):
            wrapped_x = tx % n
            for ty in range(tile_min_y, tile_max_y + 1):
                if ty < 0 or ty >= n:
                    continue
                content = _cached_tile(
                    z=layout.zoom, x=wrapped_x, y=ty, client=client, headers=headers,
                    timeout_seconds=timeout_seconds, cache_root=cache_root,
                )
                tile_left_px = tx * 256 - left
                tile_top_px = ty * 256 - top
                draw_x = tile_left_px * px_to_pt_x
                draw_y = page_h - (tile_top_px + 256) * px_to_pt_y
                pdf.drawImage(
                    ImageReader(BytesIO(content)),
                    draw_x,
                    draw_y,
                    width=256 * px_to_pt_x,
                    height=256 * px_to_pt_y,
                    preserveAspectRatio=False,
                    mask="auto",
                )
    except Exception as exc:  # requests/PDF image errors are surfaced as one operator-friendly error.
        raise ValueError("Impossibile scaricare le tile OpenStreetMap. Verifica la connessione Internet del server.") from exc
    finally:
        if owns_session:
            client.close()

    # Cornice di taglio fisico e attribuzione obbligatoria.
    pdf.setLineWidth(0.35)
    pdf.rect(0.25 * mm, 0.25 * mm, page_w - 0.5 * mm, page_h - 0.5 * mm)
    pdf.setFillColorRGB(1, 1, 1)
    pdf.rect(page_w - 42 * mm, 1.2 * mm, 40.8 * mm, 4.4 * mm, stroke=0, fill=1)
    pdf.setFillColorRGB(0.15, 0.15, 0.15)
    pdf.setFont("Helvetica", 5.2)
    pdf.drawRightString(page_w - 1.8 * mm, 2.4 * mm, OSM_ATTRIBUTION)
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()
