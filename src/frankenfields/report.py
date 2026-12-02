"""Report tables. The app shows exactly these DataFrames and the CSVs are written from them."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .config import CROP_LABELS, CROPS, NON_CROPLAND, PATTERN_LABELS, REPORT_PATTERNS

AREA_DECIMALS = 1
SHARE_DECIMALS = 2


def round_shares(values: np.ndarray, decimals: int = SHARE_DECIMALS) -> np.ndarray:
    """Percentages that sum to exactly 100 after rounding (largest-remainder method)."""
    values = np.asarray(values, dtype=float)
    total = values.sum()
    if total <= 0:
        return np.zeros_like(values)
    scale = 10 ** decimals
    raw = values / total * 100.0 * scale
    floor = np.floor(raw)
    remainder = int(round(100 * scale - floor.sum()))
    order = np.argsort(-(raw - floor), kind="stable")
    floor[order[:remainder]] += 1
    return floor / scale


def _cropland(parcels: pd.DataFrame) -> pd.DataFrame:
    return parcels[parcels["pattern"] != NON_CROPLAND]


def pattern_table(parcels: pd.DataFrame) -> pd.DataFrame:
    """Land area per cropping pattern (each cropland parcel counted once)."""
    crop = _cropland(parcels)
    rows = []
    for p in REPORT_PATTERNS:
        sub = crop[crop["pattern"] == p]
        rows.append({"pattern": p, "label": PATTERN_LABELS[p], "area_ha": round(float(sub["area_ha"].sum()), AREA_DECIMALS),
                     "parcel_count": int(len(sub))})
    df = pd.DataFrame(rows)
    df.insert(3, "share_of_cropland_pct", round_shares(df["area_ha"].to_numpy()))
    total = {"pattern": "total", "label": "Cropland total", "area_ha": round(float(df["area_ha"].sum()), AREA_DECIMALS),
             "share_of_cropland_pct": 100.0 if df["area_ha"].sum() > 0 else 0.0, "parcel_count": int(df["parcel_count"].sum())}
    return pd.concat([df, pd.DataFrame([total])], ignore_index=True)


def crop_table(parcels: pd.DataFrame) -> pd.DataFrame:
    """Sown area per crop: a double-cropped parcel counts for winter wheat and summer maize."""
    crop = _cropland(parcels)
    rows = []
    for c, pats in CROPS.items():
        sub = crop[crop["pattern"].isin(pats)]
        rows.append({"crop": c, "label": CROP_LABELS[c], "sown_area_ha": round(float(sub["area_ha"].sum()), AREA_DECIMALS),
                     "parcel_count": int(len(sub))})
    df = pd.DataFrame(rows)
    df.insert(3, "share_of_sown_area_pct", round_shares(df["sown_area_ha"].to_numpy()))
    total = {"crop": "total", "label": "Total sown area", "sown_area_ha": round(float(df["sown_area_ha"].sum()), AREA_DECIMALS),
             "share_of_sown_area_pct": 100.0 if df["sown_area_ha"].sum() > 0 else 0.0, "parcel_count": int(df["parcel_count"].sum())}
    return pd.concat([df, pd.DataFrame([total])], ignore_index=True)


def write_csv(table: pd.DataFrame, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(path, index=False, float_format="%.2f")
    return path


def read_csv(path: Path) -> pd.DataFrame:
    return pd.read_csv(path)
