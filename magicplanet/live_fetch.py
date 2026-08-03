"""Fetch a live source image and reproject it to equirectangular if needed.

For equirectangular sources the image is returned as-is (after decoding).
For geostationary sources it is remapped to a full 2048x1024 equirectangular
frame; regions not visible from the satellite are filled with black.
For earthquake sources the image is rendered via matplotlib.
"""

from __future__ import annotations

import datetime
import json

import cv2
import numpy as np
import requests
import urllib3

from . import _settings
from .live_sources import LiveSource

# ── shared HTTP helper ────────────────────────────────────────────────────────

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "image/webp,image/apng,image/*,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

def _http_get(url: str, timeout: int = 30) -> bytes:
    session = requests.Session()
    retry = urllib3.util.Retry(
        total=3,
        backoff_factor=0.5,
        status_forcelist=[429, 500, 502, 503, 504],
    )
    session.mount("https://", requests.adapters.HTTPAdapter(max_retries=retry))
    session.mount("http://",  requests.adapters.HTTPAdapter(max_retries=retry))
    try:
        resp = session.get(url, headers=_HEADERS, timeout=timeout, verify=False)
        resp.raise_for_status()
        return resp.content
    finally:
        session.close()

# ── geostationary projection constants (spherical Earth approximation) ──────
_H    = 42_164_160.0   # satellite distance from Earth centre (m)
_R    = 6_371_000.0    # mean Earth radius (m)
_MAX  = 0.151844       # GOES full-disk half-angle (rad) — ~8.7°
_EQUIRECT_W = 2048
_EQUIRECT_H = 1024

# Cache remap tables per (disk_w, disk_h, sat_lon_deg) so each source only
# pays the build cost once per session.
_remap_cache: dict[tuple, tuple[np.ndarray, np.ndarray]] = {}


def _build_geos_remap(
    disk_w: int,
    disk_h: int,
    sat_lon_deg: float,
) -> tuple[np.ndarray, np.ndarray]:
    """Return (map_x, map_y) that remap a geostationary disk → equirectangular."""
    sat_lon = np.radians(sat_lon_deg)

    # Equirectangular output grid
    ys, xs = np.mgrid[0:_EQUIRECT_H, 0:_EQUIRECT_W].astype(np.float32)
    lon = (xs / _EQUIRECT_W) * 2.0 * np.pi - np.pi      # −π … π
    lat = np.pi / 2.0 - (ys / _EQUIRECT_H) * np.pi      # π/2 … −π/2

    dlon = lon - sat_lon
    cos_lat = np.cos(lat)

    # Vector from satellite to surface point in satellite body frame
    # (x toward Earth nadir, y East, z North)
    Bx = _R * cos_lat * np.cos(dlon) - _H   # negative for visible points
    By = _R * cos_lat * np.sin(dlon)
    Bz = _R * np.sin(lat)

    # Visibility: surface point must face the satellite
    visible = cos_lat * np.cos(dlon) > (_R / _H)

    # Scan angles: positive East, positive North
    e_x = np.arctan2(By, -Bx)
    e_y = np.arctan2(Bz, np.sqrt(Bx ** 2 + By ** 2))

    # Map to disk image pixels
    # col: 0 = West (e_x = −MAX), N−1 = East (e_x = +MAX)
    # row: 0 = North (e_y = +MAX), N−1 = South (e_y = −MAX)
    map_x = ( e_x / _MAX + 1.0) * 0.5 * (disk_w - 1)
    map_y = (1.0 - e_y / _MAX) * 0.5 * (disk_h - 1)

    # Mark invisible / out-of-scan pixels as −1 → filled black by BORDER_CONSTANT
    in_scan = visible & (np.abs(e_x) <= _MAX) & (np.abs(e_y) <= _MAX)
    map_x = np.where(in_scan, map_x, -1.0).astype(np.float32)
    map_y = np.where(in_scan, map_y, -1.0).astype(np.float32)
    return map_x, map_y


def _geostationary_to_equirect(src: np.ndarray, sat_lon_deg: float) -> np.ndarray:
    h, w = src.shape[:2]
    key = (w, h, sat_lon_deg)
    if key not in _remap_cache:
        _remap_cache[key] = _build_geos_remap(w, h, sat_lon_deg)
    map_x, map_y = _remap_cache[key]
    return cv2.remap(
        src, map_x, map_y,
        interpolation=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(0, 0, 0),
    )


def _substitute_date(url: str) -> str:
    """Replace {date} with yesterday's ISO date (GIBS lags ~1 day)."""
    d = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
    return url.replace("{date}", d)


def fetch_as_equirect(source: LiveSource) -> np.ndarray:
    """Fetch the source URL and return a BGR equirectangular numpy array."""
    if source.renderer == "earthquake":
        return render_earthquake_map(source.url)

    url = _substitute_date(source.url)
    data = _http_get(url)

    arr = np.frombuffer(data, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError(f"Could not decode image from {url}")

    if source.input_proj == "geostationary":
        img = _geostationary_to_equirect(img, source.sat_lon_deg)

    return img


# ── Earthquake overlay renderer ───────────────────────────────────────────────

_COUNTRIES_URL = (
    "https://raw.githubusercontent.com/nvkelso/natural-earth-vector"
    "/master/geojson/ne_110m_admin_0_countries.geojson"
)
_OUT_W, _OUT_H = 2048, 1024
_DPI = 100


def _fetch_json(url: str) -> dict:
    return json.loads(_http_get(url))


def _load_world_countries() -> dict:
    """Download world countries GeoJSON once; cache to disk."""
    cache = _settings.cache_dir() / "ne_110m_countries.geojson"
    if not cache.is_file():
        cache.write_bytes(_http_get(_COUNTRIES_URL, timeout=60))
    return json.loads(cache.read_text(encoding="utf-8"))


def _rings(geom: dict):
    """Yield coordinate rings from a Polygon or MultiPolygon geometry."""
    if geom["type"] == "Polygon":
        yield from geom["coordinates"]
    elif geom["type"] == "MultiPolygon":
        for polygon in geom["coordinates"]:
            yield from polygon


def _centroid(geom: dict) -> tuple[float, float]:
    """Approximate centroid of the geometry's largest exterior ring."""
    best: list = []
    if geom["type"] == "Polygon":
        best = geom["coordinates"][0]
    elif geom["type"] == "MultiPolygon":
        best = max(geom["coordinates"], key=lambda p: len(p[0]))[0]
    if not best:
        return 0.0, 0.0
    lons = [p[0] for p in best]
    lats = [p[1] for p in best]
    return sum(lons) / len(lons), sum(lats) / len(lats)


def _bbox_area(geom: dict) -> float:
    """Rough bounding-box area in degrees² (for label-threshold filtering)."""
    try:
        pts: list = []
        if geom["type"] == "Polygon":
            pts = geom["coordinates"][0]
        elif geom["type"] == "MultiPolygon":
            for poly in geom["coordinates"]:
                pts.extend(poly[0])
        if not pts:
            return 0.0
        lons = [p[0] for p in pts]
        lats = [p[1] for p in pts]
        return (max(lons) - min(lons)) * (max(lats) - min(lats))
    except Exception:
        return 0.0


def _mag_color(mag: float) -> str:
    if mag < 3.0: return "#00dd55"
    if mag < 4.0: return "#ffdd00"
    if mag < 5.0: return "#ff8800"
    if mag < 6.0: return "#ff2200"
    if mag < 7.0: return "#cc0000"
    return "#cc00cc"


def _mag_size(mag: float) -> float:
    return max(6.0, 3.5 ** (mag - 1.5))


def render_earthquake_map(feed_url: str) -> np.ndarray:
    """Render a labeled political world map with USGS earthquake data overlaid.

    Returns a 2048×1024 BGR equirectangular numpy array.
    Uses the matplotlib Agg backend directly so it doesn't interfere with Qt.
    """
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    from matplotlib.patches import Polygon as MplPolygon

    countries = _load_world_countries()
    quakes    = _fetch_json(feed_url)

    fig = Figure(figsize=(_OUT_W / _DPI, _OUT_H / _DPI), dpi=_DPI)
    canvas = FigureCanvasAgg(fig)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(-180, 180)
    ax.set_ylim(-90, 90)
    ax.set_aspect("equal")
    ax.axis("off")
    fig.patch.set_facecolor("#07112a")
    ax.set_facecolor("#07112a")

    # ── country polygons ──
    for feat in countries.get("features", []):
        geom = feat.get("geometry") or {}
        name = feat.get("properties", {}).get("NAME", "")
        for ring in _rings(geom):
            xs = [p[0] for p in ring]
            ys = [p[1] for p in ring]
            poly = MplPolygon(
                list(zip(xs, ys)),
                closed=True,
                facecolor="#1e2d45",
                edgecolor="#4a5878",
                linewidth=0.35,
            )
            poly.set_clip_on(True)
            ax.add_patch(poly)

        # Country name — only for large enough territories
        if _bbox_area(geom) > 12:
            cx, cy = _centroid(geom)
            ax.text(
                cx, cy, name,
                fontsize=4.2, color="#b0bcd0",
                ha="center", va="center",
                clip_on=True,
                fontfamily="DejaVu Sans",
            )

    # ── earthquake dots ──
    for feat in quakes.get("features", []):
        coords = feat.get("geometry", {}).get("coordinates", [])
        if len(coords) < 2:
            continue
        lon, lat = float(coords[0]), float(coords[1])
        props = feat.get("properties", {})
        mag   = float(props.get("mag") or 0)
        place = props.get("place") or ""

        color = _mag_color(mag)
        ax.scatter(
            lon, lat,
            s=_mag_size(mag),
            c=[color], alpha=0.80,
            linewidths=0.4, edgecolors="white",
            zorder=10,
        )
        if mag >= 5.0:
            ax.text(
                lon + 1.2, lat + 1.2,
                f"M{mag:.1f}",
                fontsize=4.5, color="white", zorder=11,
                clip_on=True,
                fontweight="bold" if mag >= 6.0 else "normal",
            )

    # ── magnitude legend ──
    legend_entries = [
        ("M 2–3", "#00dd55",  6),
        ("M 3–4", "#ffdd00", 10),
        ("M 4–5", "#ff8800", 20),
        ("M 5–6", "#ff2200", 38),
        ("M 6–7", "#cc0000", 65),
        ("M 7+",  "#cc00cc", 100),
    ]
    lx, ly = 148.0, -30.0
    ax.text(lx + 6, ly + 7, "Magnitude", fontsize=5.5, color="white",
            ha="center", va="center", fontweight="bold")
    for i, (lbl, col, sz) in enumerate(legend_entries):
        y = ly - i * 9
        ax.scatter([lx], [y], s=sz, c=[col], alpha=0.85,
                   linewidths=0.4, edgecolors="white", zorder=12)
        ax.text(lx + 6, y, lbl, fontsize=5, color="white",
                va="center", clip_on=True)

    # ── title ──
    count = len(quakes.get("features", []))
    ts    = datetime.datetime.utcnow().strftime("%Y-%m-%d  %H:%M UTC")
    ax.text(
        -178, 87,
        f"USGS Earthquakes  ·  {count} events  ·  {ts}",
        fontsize=6.5, color="white", va="top", fontweight="bold",
        clip_on=True,
    )

    # ── render to BGR numpy ──
    canvas.draw()
    buf = np.frombuffer(canvas.buffer_rgba(), dtype=np.uint8)
    buf = buf.reshape(_OUT_H, _OUT_W, 4)
    return cv2.cvtColor(buf, cv2.COLOR_RGBA2BGR)
