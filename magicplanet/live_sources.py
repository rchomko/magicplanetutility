"""Live data source definitions and custom-source persistence."""

from __future__ import annotations

from dataclasses import dataclass, asdict

from . import _settings

_GIBS = (
    "https://gibs.earthdata.nasa.gov/wms/epsg4326/best/wms.cgi"
    "?SERVICE=WMS&REQUEST=GetMap&VERSION=1.1.1"
    "&STYLES=&FORMAT={fmt}&WIDTH=2048&HEIGHT=1024"
    "&SRS=EPSG:4326&BBOX=-180,-90,180,90&TIME={{date}}"
    "&LAYERS={layer}"
)

def _gibs(name: str, layer: str, fmt: str = "image/jpeg") -> "LiveSource":
    return LiveSource(name=name, url=_GIBS.format(fmt=fmt, layer=layer))


@dataclass
class LiveSource:
    name: str
    url: str
    input_proj: str = "equirectangular"   # "equirectangular" | "geostationary"
    sat_lon_deg: float = 0.0              # only used when input_proj="geostationary"
    renderer: str = ""                    # "" = standard URL fetch; "earthquake" = rendered overlay
    builtin: bool = True

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "LiveSource":
        keys = {"name", "url", "input_proj", "sat_lon_deg", "renderer", "builtin"}
        return cls(**{k: v for k, v in d.items() if k in keys})


BUILTIN_SOURCES: list[LiveSource] = [
    LiveSource(
        name="GOES-16 East — GeoColor (Americas, ~10 min)",
        url="https://cdn.star.nesdis.noaa.gov/GOES16/ABI/FD/GEOCOLOR/1808x1808.jpg",
        input_proj="geostationary",
        sat_lon_deg=-75.0,
    ),
    LiveSource(
        name="GOES-18 West — GeoColor (Pacific, ~10 min)",
        url="https://cdn.star.nesdis.noaa.gov/GOES18/ABI/FD/GEOCOLOR/1808x1808.jpg",
        input_proj="geostationary",
        sat_lon_deg=-137.0,
    ),
    _gibs("NASA GIBS — True Color (MODIS Terra, daily)",
          "MODIS_Terra_CorrectedReflectance_TrueColor"),
    _gibs("NASA GIBS — True Color (VIIRS NOAA-20, daily)",
          "VIIRS_NOAA20_CorrectedReflectance_TrueColor"),
    _gibs("NASA GIBS — Land Surface Temp (MODIS Terra, daily)",
          "MODIS_Terra_Land_Surface_Temp_Day", fmt="image/png"),
    _gibs("NASA GIBS — Active Fires (MODIS Terra, daily)",
          "MODIS_Terra_Thermal_Anomalies_All", fmt="image/png"),
    _gibs("NASA GIBS — Aerosol / Smoke / Dust (MODIS Terra, daily)",
          "MODIS_Terra_Aerosol", fmt="image/png"),
    _gibs("NASA GIBS — Sea Surface Temp (daily)",
          "GHRSST_L4_MUR_Sea_Surface_Temperature", fmt="image/png"),
    # ── Earthquake overlays (rendered via matplotlib) ──
    LiveSource(
        name="USGS Earthquakes — M2.5+ past 24 h",
        url="https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_day.geojson",
        renderer="earthquake",
    ),
    LiveSource(
        name="USGS Earthquakes — M4.5+ past 7 days",
        url="https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_week.geojson",
        renderer="earthquake",
    ),
    LiveSource(
        name="USGS Earthquakes — M2.5+ past 7 days",
        url="https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_week.geojson",
        renderer="earthquake",
    ),
    LiveSource(
        name="USGS Earthquakes — Significant past 30 days",
        url="https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/significant_month.geojson",
        renderer="earthquake",
    ),
]


def load_custom_sources() -> list[LiveSource]:
    raw = _settings.get("custom_live_sources", [])
    out = []
    for d in raw:
        try:
            s = LiveSource.from_dict(d)
            s.builtin = False
            out.append(s)
        except Exception:
            pass
    return out


def save_custom_sources(sources: list[LiveSource]) -> None:
    _settings.put("custom_live_sources", [s.to_dict() for s in sources if not s.builtin])
