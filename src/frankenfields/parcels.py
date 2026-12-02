"""Parcel extraction: segmentation of the multi-date NDVI stack, zonal statistics, polygons."""

from __future__ import annotations

import numpy as np
import geopandas as gpd
from rasterio.features import shapes
from shapely.geometry import shape
from skimage.segmentation import felzenszwalb, relabel_sequential

from .config import ALBERS_CHINA, Params
from .grid import Grid, pixel_area_ha
from .imagery import Composites
from .runlog import RunLog

SEG_MONTHS = (4, 6, 8)  # April (wheat green), June (wheat harvested), August (maize green)


def segmentation_image(comp: Composites) -> np.ndarray:
    chans = []
    for m in SEG_MONTHS:
        a = comp.ndvi[comp.months.index(m)].copy()
        fill = np.nanmedian(a) if np.isfinite(a).any() else 0.3
        a[~np.isfinite(a)] = fill
        chans.append(np.clip((a + 0.2) / 1.2, 0.0, 1.0))
    return np.dstack(chans).astype(np.float32)


def segment(comp: Composites, inside: np.ndarray, params: Params, log: RunLog) -> np.ndarray:
    """Label raster (int32): 0 = outside county or dropped, 1..N parcels."""
    img = segmentation_image(comp)
    labels = felzenszwalb(img, scale=params.seg_scale, sigma=params.seg_sigma, min_size=params.seg_min_size, channel_axis=-1)
    labels = labels.astype(np.int32) + 1
    labels[~inside] = 0
    counts = np.bincount(labels.ravel())
    min_px = int(np.ceil(params.min_parcel_ha / pixel_area_ha(comp.grid)))
    small = counts < min_px
    small[0] = False
    labels[small[labels]] = 0
    labels, _, _ = relabel_sequential(labels)
    n = int(labels.max())
    log.ok("parcels", f"Segmented the county into {n:,} parcels (Felzenszwalb, min {params.min_parcel_ha} ha)",
           parcels=n, scale=params.seg_scale, sigma=params.seg_sigma, min_size_px=params.seg_min_size,
           dropped_small=int(small.sum()))
    return labels.astype(np.int32)


def zonal_mean(labels: np.ndarray, values: np.ndarray, n: int) -> np.ndarray:
    """Mean of `values` per label 1..n ignoring NaN; returns array of length n + 1 (index 0 unused)."""
    lab = labels.ravel()
    val = values.ravel()
    ok = (lab > 0) & np.isfinite(val)
    sums = np.bincount(lab[ok], weights=val[ok].astype(np.float64), minlength=n + 1)
    cnts = np.bincount(lab[ok], minlength=n + 1)
    with np.errstate(invalid="ignore", divide="ignore"):
        out = sums / cnts
    out[cnts == 0] = np.nan
    return out


def pixel_counts(labels: np.ndarray, n: int) -> np.ndarray:
    return np.bincount(labels.ravel(), minlength=n + 1)


def polygons(labels: np.ndarray, grid: Grid, simplify_m: float = 5.0) -> gpd.GeoDataFrame:
    """Parcel polygons with equal-area hectares; geometry returned in EPSG:4326."""
    mask = labels > 0
    geoms, ids = [], []
    for geom, value in shapes(labels, mask=mask, transform=grid.transform, connectivity=4):
        geoms.append(shape(geom))
        ids.append(int(value))
    g = gpd.GeoDataFrame({"parcel_id": ids}, geometry=geoms, crs=grid.crs)
    g = g.dissolve(by="parcel_id", as_index=False)
    g["area_ha"] = g.to_crs(ALBERS_CHINA).geometry.area / 10_000.0
    g["geometry"] = g.geometry.simplify(simplify_m, preserve_topology=True)
    return g.to_crs(4326)
