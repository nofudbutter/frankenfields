"""Per-parcel features from monthly composites."""

from __future__ import annotations

import numpy as np
import pandas as pd

from .config import MONTH_NAMES, MONTHS
from .imagery import Composites
from .parcels import zonal_mean

NDVI_COLS = [f"ndvi_{MONTH_NAMES[m].lower()}" for m in MONTHS]
NDMI_COLS = [f"ndmi_{MONTH_NAMES[m].lower()}" for m in MONTHS]
DERIVED = ["ndvi_spring_max", "ndvi_summer_max", "ndvi_may_minus_jun", "ndvi_aug_minus_jun"]
FEATURES = NDVI_COLS + NDMI_COLS + DERIVED
BASE_COLS = NDVI_COLS + NDMI_COLS
ANOM_COLS = ["a_" + c for c in BASE_COLS]
ALL_FEATURES = FEATURES + ANOM_COLS
FEATURE_SETS = {
    "raw": FEATURES,
    "anom": ANOM_COLS + ["ndvi_spring_max", "ndvi_summer_max"],
    "raw+anom": FEATURES + ANOM_COLS,
}


def add_anomalies(table: pd.DataFrame, is_cropland: pd.Series) -> pd.DataFrame:
    """Monthly values minus the county-season median over cropland parcels.

    Removes season-wide shifts (an early spring, a hazy month) so a model trained on one year
    transfers to another.
    """
    out = table.copy()
    med = out.loc[is_cropland.reindex(out.index).fillna(False).astype(bool), BASE_COLS].median()
    for col in BASE_COLS:
        out["a_" + col] = (out[col] - med[col]).astype("float32")
    return out


def add_derived(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    with np.errstate(all="ignore"):
        df["ndvi_spring_max"] = df[["ndvi_mar", "ndvi_apr", "ndvi_may"]].max(axis=1, skipna=True)
        df["ndvi_summer_max"] = df[["ndvi_jul", "ndvi_aug", "ndvi_sep"]].max(axis=1, skipna=True)
        df["ndvi_may_minus_jun"] = df["ndvi_may"] - df["ndvi_jun"]
        df["ndvi_aug_minus_jun"] = df["ndvi_aug"] - df["ndvi_jun"]
    return df


def parcel_features(labels: np.ndarray, comp: Composites, n: int) -> pd.DataFrame:
    """One row per parcel (index = parcel_id 1..n)."""
    data = {}
    for i, m in enumerate(comp.months):
        name = MONTH_NAMES[m].lower()
        data[f"ndvi_{name}"] = zonal_mean(labels, comp.ndvi[i], n)[1:]
        data[f"ndmi_{name}"] = zonal_mean(labels, comp.ndmi[i], n)[1:]
    df = pd.DataFrame(data, index=pd.RangeIndex(1, n + 1, name="parcel_id"))
    df = add_derived(df)
    return df[FEATURES].astype("float32")
