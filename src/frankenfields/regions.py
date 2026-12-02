"""County boundaries: find the county layers, attach English names, zones and cities."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import geopandas as gpd
import pyogrio
from pypinyin import lazy_pinyin

from .config import ALBERS_CHINA, CITIES, DEMO_DIR, ZONES, Settings

# Administrative suffixes (Chinese, written as escapes to keep sources ASCII) -> English.
_SUFFIXES = [
    ("\u6ee1\u65cf\u8499\u53e4\u65cf\u81ea\u6cbb\u53bf", "Manchu-Mongol Autonomous County"),
    ("\u6ee1\u65cf\u81ea\u6cbb\u53bf", "Manchu Autonomous County"),
    ("\u56de\u65cf\u81ea\u6cbb\u53bf", "Hui Autonomous County"),
    ("\u77ff\u533a", "Mining District"),
    ("\u53bf", "County"),
    ("\u5e02", "City"),
    ("\u533a", "District"),
]
# Readings that the generic pinyin converter gets wrong.
_NAME_OVERRIDES = {"130981": "Botou City", "130726": "Yu County"}

BOUNDARY_CACHE = DEMO_DIR / "hebei_demo_counties.geojson"


def english_name(name: str, code: str = "") -> str:
    if code in _NAME_OVERRIDES:
        return _NAME_OVERRIDES[code]
    name = (name or "").strip()
    for suffix, english in _SUFFIXES:
        if name.endswith(suffix) and len(name) > len(suffix):
            base = name[: -len(suffix)]
            return f"{''.join(lazy_pinyin(base)).capitalize()} {english}"
    return "".join(lazy_pinyin(name)).capitalize()


def find_county_layers(boundary_dir: Path) -> list[Path]:
    """County layers are recognised by schema (a `ctycode` field), not by file name."""
    layers = []
    for shp in sorted(boundary_dir.rglob("*.shp")):
        try:
            fields = pyogrio.read_info(shp)["fields"]
        except Exception:  # noqa: BLE001 - unreadable layers are reported by inputs.py
            continue
        if "ctycode" in list(fields):
            layers.append(shp)
    return layers


@lru_cache(maxsize=2)
def _load_from_shapefiles(boundary_dir: str) -> gpd.GeoDataFrame:
    frames = []
    for shp in find_county_layers(Path(boundary_dir)):
        g = gpd.read_file(shp)
        g = g[g["ctycode"].astype(str).str.startswith("13")]  # Hebei only (drops stray records)
        g = g.assign(source_layer=str(shp))
        frames.append(g)
    if not frames:
        raise FileNotFoundError(f"no county layer (shapefile with a 'ctycode' field) under {boundary_dir}")
    g = gpd.GeoDataFrame(__import__("pandas").concat(frames, ignore_index=True), crs=frames[0].crs)
    g["code"] = g["ctycode"].astype(str).str[:6]
    g = g[g.geometry.area > 1.0].drop_duplicates("code")
    name_col = "ctyname" if "ctyname" in g.columns else "MC"
    g["name_en"] = [english_name(n, c) for n, c in zip(g[name_col], g["code"])]
    g["city_en"] = [CITIES.get(c[:4], ("Unknown", ""))[0] for c in g["code"]]
    g["zone"] = [CITIES.get(c[:4], ("", "unknown"))[1] for c in g["code"]]
    g["zone_name"] = g["zone"].map(ZONES).fillna("Unknown")
    g["area_km2"] = g.to_crs(ALBERS_CHINA).geometry.area / 1e6
    return g[["code", "name_en", "city_en", "zone", "zone_name", "area_km2", "source_layer", "geometry"]].to_crs(4326)


def load_counties(settings: Settings | None = None) -> gpd.GeoDataFrame:
    """All Hebei counties (EPSG:4326). Falls back to the bundled demo counties."""
    settings = settings or Settings.load()
    if settings.boundary_dir and settings.boundary_dir.exists():
        return _load_from_shapefiles(str(settings.boundary_dir)).copy()
    if BOUNDARY_CACHE.exists():
        g = gpd.read_file(BOUNDARY_CACHE)
        g["code"] = g["code"].astype(str)
        return g
    raise FileNotFoundError("no county boundaries: set boundary_dir in local_data.toml")


def get_county(code: str, settings: Settings | None = None) -> gpd.GeoSeries:
    g = load_counties(settings)
    hit = g[g["code"] == str(code)]
    if hit.empty:
        raise KeyError(f"county code {code} not found among {len(g)} Hebei counties")
    return hit.iloc[0]


def export_demo_boundaries(codes: list[str], settings: Settings | None = None, simplify_m: float = 20.0) -> Path:
    """Write simplified boundaries of the demo counties (English attributes only)."""
    g = load_counties(settings)
    g = g[g["code"].isin(codes)].drop(columns=["source_layer"])
    g = g.to_crs(ALBERS_CHINA)
    g["geometry"] = g.geometry.simplify(simplify_m)
    g = g.to_crs(4326)
    BOUNDARY_CACHE.parent.mkdir(parents=True, exist_ok=True)
    BOUNDARY_CACHE.write_text(g.to_json(drop_id=True))
    json.loads(BOUNDARY_CACHE.read_text())  # validate
    return BOUNDARY_CACHE
