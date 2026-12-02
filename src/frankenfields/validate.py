"""Cross-year validation: train on one season's weak labels, predict the next, compare with its maps."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, cohen_kappa_score, confusion_matrix, f1_score

from .classify import apply_threshold, make_model
from .config import PATTERNS, Params, Settings, UNCLASSIFIED
from .features import FEATURE_SETS
from .labels import map_fractions, weak_labels
from .pipeline import build_training, demo_dir, parcelize
from .regions import get_county
from .runlog import RunLog

CAVEAT = ("Reference labels come from the historical 30 m crop maps, which are themselves model products, "
          "not field observations. Agreement measures consistency with those maps, not true accuracy.")


def reference_labels(fr: pd.DataFrame, is_cropland: pd.Series, params: Params) -> pd.Series:
    """Map-only reference for pure parcels (no imagery rules, to keep the test independent)."""
    w, m = fr["wheat_frac"], fr["maize_frac"]
    hi, lo = params.pure_present, params.pure_absent
    ref = pd.Series(np.nan, index=fr.index, dtype=object)
    ref[(w >= hi) & (m >= hi)] = "wheat_maize"
    ref[(m >= hi) & (w <= lo)] = "maize_single"
    ref[(w >= hi) & (m <= lo)] = "wheat_single"
    ref[(w <= params.other_absent) & (m <= params.other_absent)] = "other_crop"
    ref[~is_cropland.reindex(fr.index).fillna(False).astype(bool)] = np.nan
    return ref


def area_comparison(table: pd.DataFrame, fr: pd.DataFrame, pattern: pd.Series) -> pd.DataFrame:
    """Sown area of wheat and maize: prediction vs historical maps, over cropland parcels."""
    crop = table[table["is_cropland"]]
    a, f, p = crop["area_ha"], fr.reindex(crop.index), pattern.reindex(crop.index)
    rows = [
        ("winter_wheat", float((a * f["wheat_frac"]).sum()), float(a[p.isin(["wheat_maize", "wheat_single"])].sum())),
        ("maize", float((a * f["maize_frac"]).sum()), float(a[p.isin(["wheat_maize", "maize_single"])].sum())),
        ("wheat_maize_double_crop", float((a * np.minimum(f["wheat_frac"], f["maize_frac"])).sum()), float(a[p == "wheat_maize"].sum())),
    ]
    df = pd.DataFrame(rows, columns=["crop", "map_ha", "predicted_ha"])
    df["difference_pct"] = 100.0 * (df["predicted_ha"] - df["map_ha"]) / df["map_ha"].where(df["map_ha"] > 0)
    return df.round(2)


def cross_year(code: str, train_year: int = 2019, test_year: int = 2020, params: Params | None = None,
               settings: Settings | None = None, log: RunLog | None = None, prefer: str = "tabpfn",
               out_dir: Path | None = None, train: pd.DataFrame | None = None, train_from: str | None = None) -> dict:
    """Train on `train_year` (this county, or the supplied samples from `train_from`), test on `test_year`."""
    params, settings = params or Params(), settings or Settings.load()
    log = log or RunLog()
    county = get_county(code, settings)
    source = train_from or county["name_en"]
    log.info("validate", f"Cross-year test for {county['name_en']}: train on {source} {train_year} maps, predict {test_year}")
    if train is None:
        train = build_training(county, params, settings, log, years=(train_year,))
    train = train[train["year"] == train_year]
    pz = parcelize(county, test_year, params, settings, log)
    fr = map_fractions(pz.labels, pz.grid, len(pz.table), settings, test_year, log)
    cols = FEATURE_SETS[params.feature_set]
    model = make_model(params.model, cols, prefer, params.seed)
    seasonal = params.model == "seasonal"
    model.fit(train if seasonal else train[cols], train["label"])
    crop = pz.table[pz.table["is_cropland"]]
    proba = model.predict_proba(crop if seasonal else crop[cols])
    pattern, conf = apply_threshold(proba, params.threshold)
    argmax = proba.idxmax(axis=1)
    ref = reference_labels(fr, pz.table["is_cropland"], params).reindex(crop.index)
    ev = ref.notna()
    y, yhat = ref[ev].astype(str), argmax[ev].astype(str)
    labels = [c for c in PATTERNS if (y == c).any() or (yhat == c).any()]
    per_class = f1_score(y, yhat, labels=labels, average=None, zero_division=0)
    cm = confusion_matrix(y, yhat, labels=labels)
    kept = pattern[ev] != UNCLASSIFIED
    # second reference: maps AND the test season's crop calendar agree (high-confidence subset)
    hc = weak_labels(fr, pz.table, pz.table["is_cropland"], params).reindex(crop.index)
    ev2 = hc.notna()
    y2, yhat2 = hc[ev2].astype(str), argmax[ev2].astype(str)
    labels2 = [c for c in PATTERNS if (y2 == c).any() or (yhat2 == c).any()]
    result = {
        "county": {"code": code, "name": county["name_en"]},
        "train_year": train_year, "test_year": test_year, "trained_on": source, "model": model.name,
        "train_counts": {k: int(v) for k, v in train["label"].value_counts().items()},
        "reference_parcels": int(ev.sum()),
        "overall_accuracy": round(float(accuracy_score(y, yhat)), 4),
        "kappa": round(float(cohen_kappa_score(y, yhat)), 4),
        "macro_f1": round(float(f1_score(y, yhat, labels=labels, average="macro", zero_division=0)), 4),
        "per_class_f1": {c: round(float(v), 4) for c, v in zip(labels, per_class)},
        "per_class_support": {c: int((y == c).sum()) for c in labels},
        "confusion_matrix": {"labels": labels, "rows_reference_cols_predicted": cm.tolist()},
        "thresholded": {
            "threshold": params.threshold,
            "unclassified_share": round(float((pattern[ev] == UNCLASSIFIED).mean()), 4),
            "accuracy_on_classified": round(float(accuracy_score(y[kept], pattern[ev][kept])), 4) if kept.any() else None,
        },
        "high_confidence_reference": {
            "description": "parcels where the maps are pure AND the test-season NDVI follows the crop calendar",
            "parcels": int(ev2.sum()),
            "overall_accuracy": round(float(accuracy_score(y2, yhat2)), 4),
            "macro_f1": round(float(f1_score(y2, yhat2, labels=labels2, average="macro", zero_division=0)), 4),
            "per_class_f1": {c: round(float(x), 4) for c, x in zip(labels2, f1_score(y2, yhat2, labels=labels2, average=None, zero_division=0))},
            "per_class_support": {c: int((y2 == c).sum()) for c in labels2},
            "confusion_matrix": {"labels": labels2, "rows_reference_cols_predicted": confusion_matrix(y2, yhat2, labels=labels2).tolist()},
        },
        "area": area_comparison(pz.table, fr, pattern.where(pattern != UNCLASSIFIED, argmax)).to_dict(orient="records"),
        "caveat": CAVEAT,
    }
    log.ok("validate", f"{train_year} -> {test_year}: OA {result['overall_accuracy']:.3f}, macro-F1 {result['macro_f1']:.3f} "
           f"on {result['reference_parcels']:,} pure reference parcels", **{k: result[k] for k in ("overall_accuracy", "macro_f1", "kappa")})
    tag = "" if train_from is None else "_from_" + "".join(ch for ch in train_from.lower() if ch.isalnum())
    out = (out_dir or demo_dir(code)) / f"validation_{train_year}_{test_year}{tag}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=1))
    return result
