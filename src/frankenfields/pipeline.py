"""Orchestration: one county, one season -> parcels, patterns, reports, run log."""

from __future__ import annotations

import json
import platform
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import geopandas as gpd
import numpy as np
import pandas as pd

from . import __version__
from .classify import apply_threshold, make_model
from .config import DEMO_DIR, NON_CROPLAND, PATTERNS, Params, Settings
from .features import ALL_FEATURES, FEATURE_SETS, FEATURES, NDVI_COLS, add_anomalies, parcel_features
from .grid import Grid, geometry_mask, make_grid, pixel_area_ha
from .imagery import Composites, build_composites
from .inputs import inspect_inputs
from .labels import clean_by_template, describe_labels, map_fractions, sample_per_class, weak_labels
from .parcels import pixel_counts, polygons, segment, zonal_mean
from .regions import get_county
from .report import crop_table, pattern_table, write_csv
from .runlog import Event, RunLog
from .worldcover import CROPLAND, landcover

TRAIN_YEARS = (2019, 2020)
POOL_PATH = DEMO_DIR / "training_pool.parquet"
TRAIN_COLS = ["code", "parcel_id", "year", "label", "area_ha", "cropland_frac", "wheat_frac", "maize_frac"] + ALL_FEATURES


@dataclass
class Parcelized:
    """Everything derived from one season of imagery for one county (before classification)."""

    grid: Grid
    labels: np.ndarray
    table: pd.DataFrame  # index parcel_id: features, area_ha, cropland_frac, is_cropland
    geoms: gpd.GeoDataFrame
    comp: Composites


@dataclass
class RunResult:
    county: dict
    year: int
    run_dir: Path
    parcels: gpd.GeoDataFrame
    patterns: pd.DataFrame
    crops: pd.DataFrame
    log: list[dict]
    meta: dict = field(default_factory=dict)


def demo_dir(code: str) -> Path:
    return DEMO_DIR / str(code)


def parcelize(county, year: int, params: Params, settings: Settings, log: RunLog) -> Parcelized:
    code = county["code"]
    grid = make_grid(county.geometry, params.resolution)
    inside = geometry_mask(county.geometry, grid)
    log.info("grid", f"Run grid {grid.crs.to_string()} at {grid.res:.0f} m, {grid.width} x {grid.height} px "
             f"({inside.sum() * pixel_area_ha(grid) / 100:.0f} km2 inside the county)", **grid.to_dict())
    cache = settings.cache_dir / f"s2_{code}_{year}_{grid.res:.0f}m.npz"
    comp = build_composites(grid, tuple(county.geometry.bounds), year, params, log, inside, cache)

    log.start("parcels")
    wc_cache = settings.cache_dir / f"worldcover_{code}_{grid.res:.0f}m.npy"
    if wc_cache.exists():
        lc = np.load(wc_cache)
        log.ok("cropland", "Loaded cached ESA WorldCover 2021 classes for the grid")
    else:
        lc, urls = landcover(grid, tuple(county.geometry.bounds))
        np.save(wc_cache, lc)
        log.ok("cropland", f"ESA WorldCover 2021 warped onto the grid from {len(urls)} tile(s)", tiles=urls)
    labels = segment(comp, inside, params, log)
    n = int(labels.max())
    feats = parcel_features(labels, comp, n)
    crop_frac = zonal_mean(labels, (lc == CROPLAND).astype(np.float32), n)[1:]
    geoms = polygons(labels, grid)
    table = feats.copy()
    table["area_ha"] = geoms.set_index("parcel_id")["area_ha"].reindex(table.index).astype(float)
    table["pixels"] = pixel_counts(labels, n)[1:]
    table["cropland_frac"] = crop_frac
    table["is_cropland"] = table["cropland_frac"] >= params.cropland_min_frac
    table = add_anomalies(table, table["is_cropland"])
    crop_ha = float(table.loc[table["is_cropland"], "area_ha"].sum())
    log.ok("cropland", f"{int(table['is_cropland'].sum()):,} of {n:,} parcels are cropland "
           f"(>= {params.cropland_min_frac:.0%} WorldCover cropland), {crop_ha:,.0f} ha",
           cropland_parcels=int(table["is_cropland"].sum()), cropland_ha=crop_ha, seconds=log.elapsed("parcels"))
    return Parcelized(grid, labels, table, geoms, comp)


def build_training(county, params: Params, settings: Settings, log: RunLog, years=TRAIN_YEARS) -> pd.DataFrame:
    """Weak-labelled training parcels from the historical maps of the given years."""
    frames = []
    for year in years:
        pz = parcelize(county, year, params, settings, log)
        fr = map_fractions(pz.labels, pz.grid, len(pz.table), settings, year, log)
        lab = weak_labels(fr, pz.table, pz.table["is_cropland"], params)
        counts = describe_labels(lab)
        log.ok("labels", f"{year}: weak labels from the crop maps after purity and crop-calendar rules: "
               + ", ".join(f"{k} {v}" for k, v in counts.items()), year=year, **counts)
        df = pz.table.join(fr)
        df["label"] = lab
        df["year"] = year
        df["code"] = county["code"]
        df = df[df["label"].notna()]
        df, removed = clean_by_template(df, "label", NDVI_COLS)
        log.ok("labels", f"{year}: phenology consistency filter removed "
               + ", ".join(f"{k} {v}" for k, v in removed.items() if v) + f"; {len(df):,} parcels remain",
               year=year, removed=removed, remaining=describe_labels(df["label"]))
        frames.append(sample_per_class(df, "label", params.max_per_class, params.seed))
    train = pd.concat(frames)
    train.index.name = "parcel_id"
    return train.reset_index()


def load_or_build_training(county, params: Params, settings: Settings, log: RunLog, rebuild: bool = False,
                           years=TRAIN_YEARS) -> pd.DataFrame:
    """Training parcels: the bundled pool if present, else this county's own samples (built on demand)."""
    own = demo_dir(county["code"]) / "training_samples.parquet"
    for path, what in ((POOL_PATH, "pooled"), (own, "county")):
        if path.exists() and not rebuild:
            train = pd.read_parquet(path)
            log.ok("labels", f"Loaded {len(train):,} {what} training parcels from the {', '.join(map(str, sorted(train.year.unique())))} "
                   f"crop maps", **{k: int(v) for k, v in train["label"].value_counts().items()})
            return train
    if not settings.has_crop_maps:
        raise FileNotFoundError("No bundled training samples and no local crop maps configured (local_data.toml)")
    train = build_training(county, params, settings, log, years)
    own.parent.mkdir(parents=True, exist_ok=True)
    train[TRAIN_COLS].to_parquet(own, index=False)
    log.ok("labels", f"Saved {len(train):,} training parcels for {county['name_en']}")
    return train


def classify_parcels(table: pd.DataFrame, train: pd.DataFrame, params: Params, log: RunLog, prefer: str = "tabpfn"):
    t0 = time.time()
    cols = FEATURE_SETS[params.feature_set]
    model = make_model(params.model, cols, prefer, params.seed)
    model.fit(train[cols] if params.model != "seasonal" else train, train["label"])
    if model.fallback_reason:
        log.warn("classify", f"Fell back to {model.name}: {model.fallback_reason}")
    crop = table[table["is_cropland"]]
    proba = model.predict_proba(crop[cols] if params.model != "seasonal" else crop)
    pattern, conf = apply_threshold(proba, params.threshold)
    out = table.copy()
    out["pattern"] = NON_CROPLAND
    out["confidence"] = np.nan
    for p in PATTERNS:
        out[f"p_{p}"] = np.nan
    out.loc[crop.index, "pattern"] = pattern
    out.loc[crop.index, "confidence"] = conf
    for p in PATTERNS:
        out.loc[crop.index, f"p_{p}"] = proba[p]
    n_unc = int((pattern == "unclassified").sum())
    log.ok("classify", f"{model.name} classified {len(crop):,} cropland parcels in {time.time() - t0:.0f} s; "
           f"{n_unc:,} below the {params.threshold:.2f} confidence threshold are marked unclassified",
           model=model.name, parcels=len(crop), unclassified=n_unc, threshold=params.threshold,
           train_size=len(train), train_counts={k: int(v) for k, v in train["label"].value_counts().items()})
    return out, model


def run_analysis(code: str, year: int, params: Params | None = None, settings: Settings | None = None,
                 on_event: Callable[[Event], None] | None = None, out_root: Path | None = None,
                 prefer: str = "tabpfn", rebuild_training: bool = False, inspect: bool = True,
                 train: pd.DataFrame | None = None, train_years=TRAIN_YEARS) -> RunResult:
    params = params or Params()
    settings = settings or Settings.load()
    log = RunLog(on_event)
    t0 = time.time()
    county = get_county(code, settings)
    cinfo = {"code": county["code"], "name": county["name_en"], "city": county["city_en"], "zone": county["zone_name"],
             "area_km2": round(float(county["area_km2"]), 1)}
    log.info("start", f"Planting-structure analysis for {cinfo['name']} ({cinfo['city']}, {cinfo['zone']}), season {year}", **cinfo)
    if inspect:
        inspect_inputs(settings, county, years=TRAIN_YEARS, log=log)

    pz = parcelize(county, year, params, settings, log)
    if train is None:
        train = load_or_build_training(county, params, settings, log, rebuild=rebuild_training, years=train_years)
    else:
        log.ok("labels", f"Using {len(train):,} training parcels supplied by the caller",
               **{k: int(v) for k, v in train["label"].value_counts().items()})
    table, model = classify_parcels(pz.table, train, params, log, prefer)

    parcels = pz.geoms.merge(table.reset_index(), on="parcel_id", suffixes=("", "_t"))
    parcels = parcels.drop(columns=[c for c in parcels.columns if c.endswith("_t")])
    patterns, crops = pattern_table(parcels), crop_table(parcels)
    wheat = crops.loc[crops.crop == "winter_wheat", "sown_area_ha"].iloc[0]
    maize = crops.loc[crops.crop.isin(["summer_maize", "single_season_maize"]), "sown_area_ha"].sum()
    log.ok("report", f"Winter wheat {wheat:,.0f} ha, maize {maize:,.0f} ha (summer + single-season) on "
           f"{patterns.loc[patterns.pattern == 'total', 'area_ha'].iloc[0]:,.0f} ha of cropland")

    run_dir = (out_root or settings.runs_dir) / str(code) / str(year)
    run_dir.mkdir(parents=True, exist_ok=True)
    keep = ["parcel_id", "area_ha", "cropland_frac", "is_cropland", "pattern", "confidence"] + [f"p_{p}" for p in PATTERNS] + FEATURES
    out = parcels[keep + ["geometry"]].copy()
    out.loc[out["pattern"] == NON_CROPLAND, "geometry"] = None  # only cropland parcels are drawn; keeps files small
    for col in [f"p_{p}" for p in PATTERNS] + FEATURES + ["confidence", "cropland_frac"]:
        out[col] = out[col].astype("float32")
    out.to_parquet(run_dir / "parcels.parquet", index=False, compression="zstd")
    write_csv(patterns, run_dir / "pattern_report.csv")
    write_csv(crops, run_dir / "crop_report.csv")
    meta = {
        "county": cinfo, "season": year, "frankenfields": __version__, "python": platform.python_version(),
        "params": params.__dict__, "model": model.name, "scenes": pz.comp.scenes,
        "grid": pz.grid.to_dict(), "seconds": round(time.time() - t0, 1),
        "training": {"years": sorted(int(y) for y in train["year"].unique()), "size": len(train),
                     "counts": {k: int(v) for k, v in train["label"].value_counts().items()}},
        "sources": {
            "imagery": "Sentinel-2 L2A via Earth Search STAC (AWS Open Data), Copernicus data",
            "cropland": "ESA WorldCover 2021 v200",
            "weak_labels": "30 m winter wheat and maize maps of China (historical years only)",
            "boundaries": "2009 administrative boundaries (simplified for display)",
        },
    }
    log.ok("done", f"Finished in {meta['seconds']:.0f} s; outputs in {run_dir.name}/", run_dir=str(run_dir))
    log.save(run_dir / "run_log.json")
    (run_dir / "meta.json").write_text(json.dumps(meta, indent=1, default=str))
    return RunResult(cinfo, year, run_dir, parcels, patterns, crops, log.to_list(), meta)


def load_run(run_dir: Path) -> RunResult:
    parcels = gpd.read_parquet(run_dir / "parcels.parquet")
    meta = json.loads((run_dir / "meta.json").read_text())
    from .report import read_csv

    return RunResult(meta["county"], int(meta["season"]), run_dir, parcels, read_csv(run_dir / "pattern_report.csv"),
                     read_csv(run_dir / "crop_report.csv"), RunLog.load(run_dir / "run_log.json"), meta)
