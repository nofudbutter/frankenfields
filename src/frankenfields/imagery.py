"""Sentinel-2 L2A from the public Earth Search STAC catalog: search, select, read, composite.

No account is needed. Reads are windowed (Cloud-Optimized GeoTIFF) and run in a thread pool.
"""

from __future__ import annotations

import calendar
import json
import os
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.errors import RasterioIOError
from rasterio.vrt import WarpedVRT

from .config import MONTH_NAMES, MONTHS, Params
from .grid import Grid
from .runlog import RunLog

CATALOG_URL = "https://earth-search.aws.element84.com/v1"
COLLECTION = "sentinel-2-l2a"
BANDS = ("red", "nir", "swir16", "scl")
SCL_DROP = (0, 1, 3, 8, 9, 10, 11)  # no data, saturated, cloud shadow, clouds, cirrus, snow
NODATA_I16 = -32768


def gdal_env() -> dict:
    env = {
        "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
        "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif,.tiff",
        "GDAL_HTTP_MAX_RETRY": "4",
        "GDAL_HTTP_RETRY_DELAY": "2",
        "GDAL_HTTP_MULTIRANGE": "YES",
        "GDAL_HTTP_MERGE_CONSECUTIVE_RANGES": "YES",
        "VSI_CACHE": "TRUE",
        "GDAL_CACHEMAX": 512,
    }
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    if proxy:
        env["GDAL_HTTP_PROXY"] = proxy.replace("http://", "").replace("https://", "")
    return env


@dataclass(frozen=True)
class AssetRef:
    href: str
    scale: float
    offset: float


@dataclass
class Scene:
    id: str
    date: str
    tile: str
    cloud: float
    baseline: str
    assets: dict[str, AssetRef]

    @property
    def month(self) -> int:
        return int(self.date[5:7])


def scale_offset(asset_extra: dict, baseline: str, band: str, offset_applied: bool | None = None) -> tuple[float, float]:
    """Reflectance = DN * scale + offset.

    Processing baseline 04.00+ adds +1000 to DNs (offset -0.1). Earth Search harmonizes such
    scenes and sets `earthsearch:boa_offset_applied: true`, yet still lists offset -0.1 in
    `raster:bands`; applying it again drives red reflectance below zero and NDVI to ~1.
    So the catalog flag wins over `raster:bands`; the baseline rule is used only when neither
    says anything.
    """
    if band == "scl":
        return 1.0, 0.0
    rb = ((asset_extra or {}).get("raster:bands") or [{}])[0]
    scale = float(rb.get("scale") or 1e-4)
    if offset_applied is True:
        return scale, 0.0
    if offset_applied is None and rb.get("offset") is not None:
        return scale, float(rb["offset"])
    try:
        return scale, (-0.1 if float(baseline) >= 4.0 else 0.0)
    except (TypeError, ValueError):
        return scale, 0.0


def parse_item(item) -> Scene | None:
    props = item.properties
    assets = {}
    baseline = str(props.get("s2:processing_baseline", "00.00"))
    applied = props.get("earthsearch:boa_offset_applied")
    for band in BANDS:
        a = item.assets.get(band)
        if a is None:
            return None
        s, o = scale_offset(a.extra_fields, baseline, band, applied)
        assets[band] = AssetRef(a.href, s, o)
    tile = props.get("grid:code", "").replace("MGRS-", "") or item.id.split("_")[1]
    return Scene(item.id, item.datetime.date().isoformat(), tile, float(props.get("eo:cloud_cover", 100.0)), baseline, assets)


def dedupe(scenes: list[Scene]) -> list[Scene]:
    """Keep one item per (tile, date): the newest processing baseline, then the latest id."""
    best: dict[tuple[str, str], Scene] = {}
    for s in scenes:
        key = (s.tile, s.date)
        cur = best.get(key)
        if cur is None or (s.baseline, s.id) > (cur.baseline, cur.id):
            best[key] = s
    return sorted(best.values(), key=lambda s: (s.date, s.tile))


def search_scenes(bbox: tuple[float, float, float, float], year: int, params: Params, log: RunLog) -> list[Scene]:
    import pystac_client

    start = f"{year}-{MONTHS[0]:02d}-01"
    end = f"{year}-{MONTHS[-1]:02d}-{calendar.monthrange(year, MONTHS[-1])[1]}"
    for attempt in range(3):
        try:
            client = pystac_client.Client.open(CATALOG_URL)
            items = list(
                client.search(
                    collections=[COLLECTION], bbox=bbox, datetime=f"{start}/{end}",
                    query={"eo:cloud_cover": {"lt": params.max_cloud}}, max_items=3000,
                ).items()
            )
            break
        except Exception as exc:  # noqa: BLE001
            if attempt == 2:
                log.error("imagery", f"STAC search failed: {exc}", catalog=CATALOG_URL)
                raise
            time.sleep(3 * (attempt + 1))
    scenes = [s for s in (parse_item(i) for i in items) if s is not None]
    unique = dedupe(scenes)
    log.ok("imagery", f"Found {len(unique)} Sentinel-2 L2A scenes ({len(items)} catalog items, cloud < {params.max_cloud:.0f}%)",
           catalog=CATALOG_URL, tiles=sorted({s.tile for s in unique}), items=len(items), unique=len(unique))
    return unique


def select_dates(scenes: list[Scene], per_month: int) -> dict[int, list[list[Scene]]]:
    """Per month, the best acquisition dates; each date is a list of tile scenes."""
    all_tiles = {s.tile for s in scenes}
    by_month: dict[int, dict[str, list[Scene]]] = defaultdict(lambda: defaultdict(list))
    for s in scenes:
        by_month[s.month][s.date].append(s)
    chosen: dict[int, list[list[Scene]]] = {}
    for month in MONTHS:
        dates = by_month.get(month, {})

        def score(item):
            _, ss = item
            missing = 1.0 - len({x.tile for x in ss}) / max(len(all_tiles), 1)
            return np.mean([x.cloud for x in ss]) + 40.0 * missing

        ranked = sorted(dates.items(), key=score)[:per_month]
        chosen[month] = [ss for _, ss in sorted(ranked)]
    return chosen


def _read_asset(ref: AssetRef, grid: Grid, resampling: Resampling) -> np.ndarray | None:
    with rasterio.Env(**gdal_env()):
        for attempt in range(3):
            try:
                with rasterio.open(ref.href) as src:
                    with WarpedVRT(src, crs=grid.crs, transform=grid.transform, width=grid.width, height=grid.height,
                                   resampling=resampling, src_nodata=0, nodata=0) as vrt:
                        return vrt.read(1)
            except (RasterioIOError, OSError):
                time.sleep(2 * (attempt + 1))
    return None


def _scene_indices(dn: dict[str, np.ndarray], scene: Scene) -> tuple[np.ndarray, np.ndarray]:
    """NDVI and NDMI for one scene on the grid; NaN where masked."""
    scl = dn["scl"]
    valid = (dn["red"] > 0) & (dn["nir"] > 0) & (dn["swir16"] > 0) & (scl > 0) & ~np.isin(scl, SCL_DROP)
    refl = {}
    for band in ("red", "nir", "swir16"):
        a = scene.assets[band]
        refl[band] = np.maximum(dn[band].astype(np.float32) * a.scale + a.offset, 1e-4)
    with np.errstate(invalid="ignore", divide="ignore"):
        ndvi = (refl["nir"] - refl["red"]) / (refl["nir"] + refl["red"])
        ndmi = (refl["nir"] - refl["swir16"]) / (refl["nir"] + refl["swir16"])
    ndvi[~valid] = np.nan
    ndmi[~valid] = np.nan
    return ndvi.astype(np.float32), ndmi.astype(np.float32)


def max_ndvi_composite(stack_v: np.ndarray, stack_m: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Maximum-NDVI composite; NDMI comes from the same observation.

    Haze and residual clouds that the SCL misses always lower NDVI, so the greenest clear
    observation of the month is the most reliable one.
    """
    filled = np.where(np.isnan(stack_v), -np.inf, stack_v)
    idx = np.argmax(filled, axis=0)
    v = np.take_along_axis(stack_v, idx[None], axis=0)[0]
    m = np.take_along_axis(stack_m, idx[None], axis=0)[0]
    return v.astype(np.float32), m.astype(np.float32)


@dataclass
class Composites:
    grid: Grid
    months: list[int]
    ndvi: np.ndarray  # (M, H, W) float32, NaN = no valid observation
    ndmi: np.ndarray
    nobs: np.ndarray  # (M, H, W) uint8
    scenes: dict[str, list[dict]] = field(default_factory=dict)

    def save(self, path: Path) -> None:
        def q(a):
            out = np.where(np.isnan(a), NODATA_I16, np.round(a * 10000)).astype(np.int16)
            return out
        np.savez_compressed(path, ndvi=q(self.ndvi), ndmi=q(self.ndmi), nobs=self.nobs, months=np.array(self.months),
                            grid=json.dumps(self.grid.to_dict()), scenes=json.dumps(self.scenes))

    @classmethod
    def load(cls, path: Path) -> "Composites":
        z = np.load(path, allow_pickle=False)

        def dq(a):
            out = a.astype(np.float32) / 10000.0
            out[a == NODATA_I16] = np.nan
            return out
        return cls(Grid.from_dict(json.loads(str(z["grid"]))), [int(m) for m in z["months"]], dq(z["ndvi"]), dq(z["ndmi"]),
                   z["nobs"], json.loads(str(z["scenes"])))


def build_composites(grid: Grid, bbox: tuple, year: int, params: Params, log: RunLog,
                     inside: np.ndarray | None = None, cache_path: Path | None = None) -> Composites:
    """Monthly maximum-NDVI composites (March-September) on `grid`."""
    if cache_path and cache_path.exists():
        comp = Composites.load(cache_path)
        log.ok("imagery", f"Loaded cached composites for {year} ({cache_path.name})", cache=str(cache_path))
        _coverage_report(comp, inside, log)
        return comp

    t0 = time.time()
    scenes = search_scenes(bbox, year, params, log)
    chosen = select_dates(scenes, params.dates_per_month)
    M = len(MONTHS)
    ndvi = np.full((M, *grid.shape), np.nan, dtype=np.float32)
    ndmi = np.full((M, *grid.shape), np.nan, dtype=np.float32)
    nobs = np.zeros((M, *grid.shape), dtype=np.uint8)
    used: dict[str, list[dict]] = {}
    resampling = {"red": Resampling.nearest, "nir": Resampling.nearest, "swir16": Resampling.bilinear, "scl": Resampling.nearest}
    n_read = n_fail = 0
    with ThreadPoolExecutor(max_workers=params.workers) as pool:
        for mi, month in enumerate(MONTHS):
            dates = chosen.get(month, [])
            if not dates:
                log.warn("imagery", f"{MONTH_NAMES[month]} {year}: no scene with cloud < {params.max_cloud:.0f}%")
                used[str(month)] = []
                continue
            jobs = {}
            for di, tile_scenes in enumerate(dates):
                for s in tile_scenes:
                    for band in BANDS:
                        jobs[(di, s.id, band)] = pool.submit(_read_asset, s.assets[band], grid, resampling[band])
            per_date_ndvi, per_date_ndmi = [], []
            for di, tile_scenes in enumerate(dates):
                d_ndvi = np.full(grid.shape, np.nan, dtype=np.float32)
                d_ndmi = np.full(grid.shape, np.nan, dtype=np.float32)
                for s in tile_scenes:
                    dn = {band: jobs[(di, s.id, band)].result() for band in BANDS}
                    n_read += len(BANDS)
                    if any(v is None for v in dn.values()):
                        n_fail += 1
                        log.warn("imagery", f"Skipped scene {s.id}: read failed after retries")
                        continue
                    a, b = _scene_indices(dn, s)
                    fill = np.isnan(d_ndvi) & ~np.isnan(a)
                    d_ndvi[fill] = a[fill]
                    d_ndmi[fill] = b[fill]
                per_date_ndvi.append(d_ndvi)
                per_date_ndmi.append(d_ndmi)
            stack_v = np.stack(per_date_ndvi)
            stack_m = np.stack(per_date_ndmi)
            ndvi[mi], ndmi[mi] = max_ndvi_composite(stack_v, stack_m)
            nobs[mi] = (~np.isnan(stack_v)).sum(axis=0).astype(np.uint8)
            used[str(month)] = [{"date": ss[0].date, "tiles": [x.tile for x in ss], "cloud": round(float(np.mean([x.cloud for x in ss])), 1),
                                 "ids": [x.id for x in ss]} for ss in dates]
            log.info("imagery", f"{MONTH_NAMES[month]} {year}: composite from {len(dates)} date(s) "
                     f"({', '.join(d['date'] for d in used[str(month)])})", month=month, dates=used[str(month)])
            del stack_v, stack_m, per_date_ndvi, per_date_ndmi
    comp = Composites(grid, list(MONTHS), ndvi, ndmi, nobs, used)
    log.ok("imagery", f"Built {M} monthly composites in {time.time() - t0:.0f} s ({n_read} band reads, {n_fail} failed scenes)",
           seconds=round(time.time() - t0, 1), reads=n_read, failed=n_fail)
    _coverage_report(comp, inside, log)
    if cache_path:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        comp.save(cache_path)
    return comp


def _coverage_report(comp: Composites, inside: np.ndarray | None, log: RunLog) -> None:
    mask = inside if inside is not None else np.ones(comp.grid.shape, bool)
    n = max(int(mask.sum()), 1)
    cov = {}
    for mi, month in enumerate(comp.months):
        valid = float((comp.nobs[mi][mask] >= 1).sum()) / n
        two = float((comp.nobs[mi][mask] >= 2).sum()) / n
        cov[MONTH_NAMES[month]] = round(valid, 3)
        if two < 0.5:
            log.warn("imagery", f"{MONTH_NAMES[month]}: low coverage, {100 * two:.0f}% of the county has 2+ clear observations "
                     f"({100 * valid:.0f}% has at least one)", month=month, valid_frac=valid, two_obs_frac=two)
    log.info("imagery", "Share of county pixels with a clear observation per month", coverage=cov)
