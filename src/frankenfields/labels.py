"""Weak labels from historical 30 m crop maps (winter wheat and maize, 2016-2020)."""

from __future__ import annotations

import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
from rasterio.enums import Resampling

from .config import PATTERNS, Params, Settings
from .grid import Grid, warp_to_grid
from .parcels import zonal_mean
from .runlog import RunLog

MAP_YEARS = range(2016, 2021)


def wheat_member(year: int) -> str:
    return "China_wheat_classifyMap-2020-8province.tif" if year == 2020 else f"China_wheat_classifyMap-{year}.tif"


def wheat_path(settings: Settings, year: int) -> Path:
    """Extract the requested year from the zip once (random access inside a zip is slow)."""
    if not settings.wheat_zip or not settings.wheat_zip.exists():
        raise FileNotFoundError("winter wheat maps: set wheat_zip in local_data.toml")
    member = wheat_member(year)
    out = settings.cache_dir / "crop_maps" / member
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(settings.wheat_zip) as z:
            if member not in z.namelist():
                raise FileNotFoundError(f"{member} not found in {settings.wheat_zip.name}")
            z.extract(member, out.parent)
    return out


def maize_path(settings: Settings, year: int) -> Path:
    if not settings.maize_dir or not settings.maize_dir.exists():
        raise FileNotFoundError("maize maps: set maize_dir in local_data.toml (extracted .rar)")
    p = settings.maize_dir / str(year) / f"classified-{year}-Hebei-maize-ALBERS-v11.1.tif"
    if not p.exists():
        raise FileNotFoundError(f"maize map for {year} not found: {p}")
    return p


def map_fractions(labels: np.ndarray, grid: Grid, n: int, settings: Settings, year: int, log: RunLog) -> pd.DataFrame:
    """Share of wheat and maize map pixels inside each parcel."""
    out = {}
    for crop, path in (("wheat", wheat_path(settings, year)), ("maize", maize_path(settings, year))):
        arr = warp_to_grid(str(path), grid, Resampling.nearest)
        out[f"{crop}_frac"] = zonal_mean(labels, (arr == 1).astype(np.float32), n)[1:]
        log.info("labels", f"{year} {crop} map warped onto the run grid (source CRS read from file)", path=path.name)
    return pd.DataFrame(out, index=pd.RangeIndex(1, n + 1, name="parcel_id"))


def weak_labels(fr: pd.DataFrame, feats: pd.DataFrame, is_cropland: pd.Series, params: Params) -> pd.Series:
    """Pure-parcel labels that also agree with the crop calendar; NaN where not usable."""
    w, m = fr["wheat_frac"], fr["maize_frac"]
    spring, summer = feats["ndvi_spring_max"], feats["ndvi_summer_max"]
    hi, lo = params.pure_present, params.pure_absent
    lab = pd.Series(np.nan, index=fr.index, dtype=object)
    lab[(w >= hi) & (m >= hi) & (spring >= 0.5) & (summer >= 0.5)] = "wheat_maize"
    lab[(m >= hi) & (w <= lo) & (summer >= 0.5) & (spring < 0.4)] = "maize_single"
    # "wheat only" must also look bare in summer: a green summer means the maize map missed the maize
    lab[(w >= hi) & (m <= lo) & (spring >= 0.5) & (summer < 0.6)] = "wheat_single"
    lab[(w <= params.other_absent) & (m <= params.other_absent)] = "other_crop"
    lab[~is_cropland.reindex(fr.index).fillna(False).astype(bool)] = np.nan
    return lab


def clean_by_template(df: pd.DataFrame, label_col: str, curve_cols: list[str], quantile: float = 0.9) -> tuple[pd.DataFrame, dict]:
    """Phenology consistency filter.

    Each class gets a template = median NDVI curve of its labelled parcels. A parcel is kept
    only if its own class template is the closest one (RMSE over available months) and its
    distance is within the class's `quantile`. This removes parcels where the historical maps
    say one thing and the season's imagery shows another.
    """
    curves = df[curve_cols].to_numpy(dtype=float)
    classes = [c for c in PATTERNS if (df[label_col] == c).sum() >= 5]
    templates = {c: np.nanmedian(curves[(df[label_col] == c).to_numpy()], axis=0) for c in classes}
    dist = {}
    for c, t in templates.items():
        with np.errstate(invalid="ignore"):
            dist[c] = np.sqrt(np.nanmean((curves - t) ** 2, axis=1))
    dmat = pd.DataFrame(dist, index=df.index)
    nearest = dmat.idxmin(axis=1)
    own = pd.Series([dmat.at[i, l] if l in dmat.columns else np.nan for i, l in zip(df.index, df[label_col])], index=df.index)
    keep = nearest.eq(df[label_col])
    for c in classes:
        sel = df[label_col] == c
        if sel.any():
            keep &= ~sel | (own <= own[sel].quantile(quantile))
    removed = {c: int(((df[label_col] == c) & ~keep).sum()) for c in PATTERNS}
    return df[keep], removed


def sample_per_class(df: pd.DataFrame, label_col: str, cap: int, seed: int) -> pd.DataFrame:
    parts = []
    for cls in PATTERNS:
        sub = df[df[label_col] == cls]
        if len(sub) > cap:
            sub = sub.sample(cap, random_state=seed)
        parts.append(sub)
    return pd.concat(parts)


def describe_labels(lab: pd.Series) -> dict[str, int]:
    vc = lab.value_counts()
    return {c: int(vc.get(c, 0)) for c in PATTERNS}
