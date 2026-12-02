"""Input inventory: what each input is, where it is, its format, CRS, resolution and coverage."""

from __future__ import annotations

import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path

import pyogrio
import rasterio
import requests
from pypinyin import lazy_pinyin
from pyproj import CRS, Transformer

from .config import Settings
from .imagery import CATALOG_URL, COLLECTION, gdal_env
from .runlog import RunLog
from .worldcover import URL as WORLDCOVER_URL, tiles_for_bbox

SHAPEFILE_SIDECARS = (".shx", ".dbf", ".prj")
UNSUPPORTED_ARCHIVES = {".rar": "RAR archives cannot be read directly; extract first, e.g. `bsdtar -xf <file>.rar`",
                        ".7z": "7z archives cannot be read directly; extract first",
                        ".gdb": "Esri File Geodatabase is not a supported input for this pipeline"}


def _ascii_segment(seg: str) -> str:
    if seg.isascii():
        return seg
    out = "".join(lazy_pinyin(seg))
    return out[:1].upper() + out[1:]


def display_path(path: str | Path, settings: Settings) -> str:
    """Path relative to the configured data root, transliterated to ASCII (no local user paths)."""
    p = str(path)
    if p.startswith(("http://", "https://")):
        return p
    p = p.replace("/vsizip/", "")
    for key, root in (("boundary_dir", settings.boundary_dir), ("maize_dir", settings.maize_dir),
                      ("wheat_zip", settings.wheat_zip), ("cache_dir", settings.cache_dir)):
        if root and p.startswith(str(root)):
            rel = p[len(str(root)):].strip("/")
            parts = [key] + [_ascii_segment(x) for x in rel.split("/") if x]
            return "/".join(parts)
    return "/".join(_ascii_segment(x) for x in Path(p).parts[-2:])


class InputError(Exception):
    """A required input is missing, incomplete or unsupported."""


@dataclass
class InputRecord:
    name: str
    role: str
    location: str
    format: str = ""
    crs: str = ""
    resolution: str = ""
    covers_county: bool | None = None
    status: str = "ok"
    message: str = ""


def crs_difference(a: CRS, b: CRS) -> str:
    """Human-readable difference between two CRSs ('' if equivalent)."""
    if a.equals(b, ignore_axis_order=True):
        return ""
    da, db = a.to_dict(), b.to_dict()
    keys = ["proj", "lat_0", "lon_0", "lat_1", "lat_2", "x_0", "y_0", "datum", "ellps", "zone"]
    diffs = [f"{k} {da.get(k)} vs {db.get(k)}" for k in keys if da.get(k) != db.get(k)]
    return "; ".join(diffs) or "different definitions"


def short_crs(c) -> str:
    c = CRS.from_user_input(c)
    d = c.to_dict()
    if d.get("proj") == "aea":
        return f"Albers equal-area (lon_0={d.get('lon_0')}, lat_1={d.get('lat_1')}, lat_2={d.get('lat_2')})"
    if c.to_epsg():
        return f"EPSG:{c.to_epsg()} {c.name}"
    return c.name


def _covers(bounds, src_crs: CRS, county_bounds_wgs84) -> bool:
    t = Transformer.from_crs("EPSG:4326", src_crs, always_xy=True)
    minx, miny, maxx, maxy = county_bounds_wgs84
    xs, ys = t.transform([minx, maxx, minx, maxx], [miny, miny, maxy, maxy])
    return bounds[0] <= min(xs) and bounds[2] >= max(xs) and bounds[1] <= min(ys) and bounds[3] >= max(ys)


def inspect_shapefile(shp: Path, role: str) -> InputRecord:
    rec = InputRecord(shp.name, role, str(shp), "ESRI Shapefile")
    missing = [ext for ext in SHAPEFILE_SIDECARS if not shp.with_suffix(ext).exists()]
    if missing:
        rec.status, rec.message = "error", f"incomplete shapefile, missing {', '.join(missing)}"
        return rec
    try:
        info = pyogrio.read_info(shp)
    except Exception as exc:  # noqa: BLE001
        rec.status, rec.message = "error", f"unreadable shapefile: {exc}"
        return rec
    rec.crs = short_crs(CRS.from_user_input(info["crs"])) if info.get("crs") else "missing"
    rec.message = f"{info['features']} features, {info['geometry_type']}"
    if not info.get("crs"):
        rec.status, rec.message = "error", "no CRS (.prj unreadable)"
    return rec


def inspect_raster(path: str, name: str, role: str, fmt: str, county_bounds, ref_crs: CRS | None) -> InputRecord:
    rec = InputRecord(name, role, path, fmt)
    try:
        with rasterio.Env(**gdal_env()), rasterio.open(path) as src:
            rec.crs = short_crs(src.crs)
            rec.resolution = f"{abs(src.res[0]):.0f} m" if src.crs.is_projected else f"{abs(src.res[0]):.6f} deg"
            rec.covers_county = _covers(src.bounds, src.crs, county_bounds) if county_bounds else None
            notes = [f"{src.width}x{src.height} px, {src.dtypes[0]}, nodata={src.nodata}"]
            if ref_crs is not None:
                diff = crs_difference(CRS.from_user_input(src.crs), ref_crs)
                if diff:
                    rec.status = "warn"
                    notes.append(f"CRS differs from the boundaries ({diff}); will reproject explicitly")
            if rec.covers_county is False:
                rec.status = "error"
                notes.append("does not cover the county")
            rec.message = "; ".join(notes)
    except Exception as exc:  # noqa: BLE001
        rec.status, rec.message = "error", f"cannot open: {exc}"
    return rec


def inspect_inputs(settings: Settings, county=None, years: tuple[int, ...] = (2019, 2020), log: RunLog | None = None,
                   check_network: bool = True) -> list[InputRecord]:
    """Inventory of every input. `county` is a row from regions.load_counties() or None."""
    log = log or RunLog()
    recs: list[InputRecord] = []
    cb = tuple(county.geometry.bounds) if county is not None else None
    boundary_crs = None

    # 1. Boundaries
    if settings.boundary_dir and settings.boundary_dir.exists():
        from .regions import find_county_layers

        layers = find_county_layers(settings.boundary_dir)
        all_shp = sorted(settings.boundary_dir.rglob("*.shp"))
        for shp in all_shp:
            if shp in layers:
                rec = inspect_shapefile(shp, "county boundaries")
                rec.name = f"{_ascii_segment(shp.parent.name)} zone county layer"
                recs.append(rec)
        for shp in all_shp:
            if shp not in layers and any(not shp.with_suffix(e).exists() for e in SHAPEFILE_SIDECARS):
                recs.append(inspect_shapefile(shp, "boundaries (other layer)"))
        if layers:
            boundary_crs = CRS.from_user_input(pyogrio.read_info(layers[0])["crs"])
        else:
            recs.append(InputRecord("county layer", "county boundaries", str(settings.boundary_dir), status="error",
                                    message="no shapefile with a 'ctycode' field found"))
    else:
        from .regions import BOUNDARY_CACHE

        if BOUNDARY_CACHE.exists():
            recs.append(InputRecord(BOUNDARY_CACHE.name, "county boundaries", str(BOUNDARY_CACHE), "GeoJSON", "EPSG:4326 WGS 84",
                                    message="bundled demo counties (simplified)"))
        else:
            recs.append(InputRecord("boundaries", "county boundaries", str(settings.boundary_dir), status="error",
                                    message="boundary_dir not set or missing"))

    # 2. Historical crop maps (only needed to build training samples)
    if settings.wheat_zip and settings.wheat_zip.exists():
        try:
            members = zipfile.ZipFile(settings.wheat_zip).namelist()
        except zipfile.BadZipFile as exc:
            members = []
            recs.append(InputRecord(settings.wheat_zip.name, "winter wheat maps", str(settings.wheat_zip), "ZIP", status="error",
                                    message=f"corrupt zip: {exc}"))
        from .labels import wheat_member

        for y in years:
            m = wheat_member(y)
            if m not in members:
                recs.append(InputRecord(m, "winter wheat map", str(settings.wheat_zip), "GeoTIFF in ZIP", status="error",
                                        message=f"{m} not in archive"))
                continue
            recs.append(inspect_raster(f"/vsizip/{settings.wheat_zip}/{m}", m, f"winter wheat map {y}", "GeoTIFF in ZIP", cb, boundary_crs))
    else:
        recs.append(InputRecord("winter wheat maps", "weak labels", str(settings.wheat_zip or ""), status="warn",
                                message="not configured; bundled training samples will be used"))
    if settings.maize_dir and settings.maize_dir.exists():
        for y in years:
            p = settings.maize_dir / str(y) / f"classified-{y}-Hebei-maize-ALBERS-v11.1.tif"
            if p.exists():
                recs.append(inspect_raster(str(p), p.name, f"maize map {y}", "GeoTIFF", cb, boundary_crs))
            else:
                rars = sorted(settings.maize_dir.parent.glob("*.rar"))
                msg = f"missing {p.name}"
                if rars:
                    msg += f"; found {rars[0].name}: {UNSUPPORTED_ARCHIVES['.rar']}"
                recs.append(InputRecord(p.name, f"maize map {y}", str(p), status="error", message=msg))
    else:
        recs.append(InputRecord("maize maps", "weak labels", str(settings.maize_dir or ""), status="warn",
                                message="not configured; bundled training samples will be used"))

    # 3. Online sources
    if check_network:
        try:
            r = requests.get(f"{CATALOG_URL}/collections/{COLLECTION}", timeout=20)
            ok = r.status_code == 200
            recs.append(InputRecord("Sentinel-2 L2A", "imagery", f"{CATALOG_URL}/collections/{COLLECTION}", "STAC API + Cloud-Optimized GeoTIFF",
                                    "UTM (per MGRS tile)", "10 m (red, nir), 20 m (swir16, scl)", True if ok else None,
                                    "ok" if ok else "error", "catalog reachable" if ok else f"HTTP {r.status_code}"))
        except requests.RequestException as exc:
            recs.append(InputRecord("Sentinel-2 L2A", "imagery", CATALOG_URL, "STAC API", status="error", message=f"catalog unreachable: {exc}"))
        if cb:
            for tile in tiles_for_bbox(cb):
                url = WORLDCOVER_URL.format(tile=tile)
                recs.append(inspect_raster(url, f"WorldCover {tile}", "cropland mask", "Cloud-Optimized GeoTIFF", cb, None))
                recs[-1].covers_county = None  # a county may span several tiles

    for r in recs:
        r.location = display_path(r.location, settings)
        r.message = r.message.replace(str(settings.boundary_dir or "\0"), "boundary_dir")
        level = {"ok": "ok", "warn": "warn", "error": "error"}[r.status]
        log.event("inspect", level, f"{r.role}: {r.name} [{r.format or 'n/a'}] {r.crs} {r.resolution} - {r.message}".strip(),
                  record=asdict(r))
    return recs


def require_ok(records: list[InputRecord], roles_prefix: tuple[str, ...]) -> None:
    bad = [r for r in records if r.status == "error" and r.role.startswith(roles_prefix)]
    if bad:
        raise InputError("; ".join(f"{r.name}: {r.message}" for r in bad))
