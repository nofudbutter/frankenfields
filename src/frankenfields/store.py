"""Finding saved runs, re-applying a confidence threshold, and summaries shared by the app and MCP."""

from __future__ import annotations

import json
from pathlib import Path

import geopandas as gpd
import pandas as pd

from .classify import apply_threshold
from .config import DEMO_DIR, MONTH_NAMES, MONTHS, NON_CROPLAND, PATTERN_LABELS, PATTERNS, Settings
from .pipeline import RunResult, load_run
from .report import crop_table, pattern_table


def run_dirs(settings: Settings | None = None) -> list[Path]:
    settings = settings or Settings.load()
    found = []
    for root in (DEMO_DIR, settings.runs_dir):
        if root.exists():
            found += [p.parent for p in root.glob("*/*/meta.json")]
    return sorted(set(found))


def available_runs(settings: Settings | None = None) -> pd.DataFrame:
    rows = []
    for d in run_dirs(settings):
        meta = json.loads((d / "meta.json").read_text())
        rows.append({"code": meta["county"]["code"], "county": meta["county"]["name"], "season": int(meta["season"]),
                     "bundled": d.is_relative_to(DEMO_DIR), "path": str(d)})
    return pd.DataFrame(rows, columns=["code", "county", "season", "bundled", "path"])


def find_run(code: str, season: int, settings: Settings | None = None) -> Path | None:
    runs = available_runs(settings)
    hit = runs[(runs.code == str(code)) & (runs.season == int(season))]
    if hit.empty:
        return None
    return Path(hit.sort_values("bundled").iloc[0]["path"])  # a fresh local run wins over the bundled one


def rethreshold(parcels: gpd.GeoDataFrame, threshold: float) -> gpd.GeoDataFrame:
    """Re-label cropland parcels for another confidence threshold using the stored probabilities."""
    out = parcels.copy()
    crop = out["pattern"] != NON_CROPLAND
    proba = out.loc[crop, [f"p_{p}" for p in PATTERNS]]
    proba.columns = PATTERNS
    pattern, conf = apply_threshold(proba, threshold)
    out.loc[crop, "pattern"] = pattern
    out.loc[crop, "confidence"] = conf
    return out


def with_threshold(run: RunResult, threshold: float) -> RunResult:
    if abs(threshold - float(run.meta["params"]["threshold"])) < 1e-9:
        return run
    parcels = rethreshold(run.parcels, threshold)
    return RunResult(run.county, run.year, run.run_dir, parcels, pattern_table(parcels), crop_table(parcels), run.log, run.meta)


def load(code: str, season: int, threshold: float | None = None, settings: Settings | None = None) -> RunResult | None:
    d = find_run(code, season, settings)
    if d is None:
        return None
    run = load_run(d)
    return with_threshold(run, threshold) if threshold is not None else run


def table_markdown(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for _, r in df.iterrows():
        lines.append("| " + " | ".join(f"{v:,.2f}" if isinstance(v, float) else str(v) for v in r.values) + " |")
    return "\n".join(lines)


def summary(run: RunResult) -> dict:
    crops = run.crops.set_index("crop")
    pats = run.patterns.set_index("pattern")
    return {
        "county": run.county, "season": run.year, "model": run.meta.get("model"),
        "threshold": run.meta["params"]["threshold"] if "params" in run.meta else None,
        "cropland_ha": float(pats.loc["total", "area_ha"]),
        "winter_wheat_ha": float(crops.loc["winter_wheat", "sown_area_ha"]),
        "summer_maize_ha": float(crops.loc["summer_maize", "sown_area_ha"]),
        "single_season_maize_ha": float(crops.loc["single_season_maize", "sown_area_ha"]),
        "double_cropped_share_of_cropland_pct": float(pats.loc["wheat_maize", "share_of_cropland_pct"]),
        "unclassified_share_of_cropland_pct": float(pats.loc["unclassified", "share_of_cropland_pct"]),
        "crop_table": run.crops.to_dict(orient="records"),
        "pattern_table": run.patterns.to_dict(orient="records"),
        "run_dir": str(run.run_dir),
    }


def explain(run: RunResult, parcel_id: int) -> dict:
    row = run.parcels[run.parcels["parcel_id"] == int(parcel_id)]
    if row.empty:
        raise KeyError(f"parcel {parcel_id} not found (valid ids 1..{int(run.parcels['parcel_id'].max())})")
    r = row.iloc[0]
    c = r.geometry.centroid
    curve = {MONTH_NAMES[m]: (None if pd.isna(r[f"ndvi_{MONTH_NAMES[m].lower()}"]) else round(float(r[f"ndvi_{MONTH_NAMES[m].lower()}"]), 3))
             for m in MONTHS}
    probs = {p: (None if pd.isna(r[f"p_{p}"]) else round(float(r[f"p_{p}"]), 3)) for p in PATTERNS}
    return {
        "parcel_id": int(r["parcel_id"]), "pattern": r["pattern"], "pattern_label": PATTERN_LABELS.get(r["pattern"], r["pattern"]),
        "confidence": None if pd.isna(r["confidence"]) else round(float(r["confidence"]), 3),
        "probabilities": probs, "area_ha": round(float(r["area_ha"]), 3),
        "cropland_fraction": round(float(r["cropland_frac"]), 3), "centroid_lon_lat": [round(c.x, 5), round(c.y, 5)],
        "monthly_ndvi": curve,
    }
