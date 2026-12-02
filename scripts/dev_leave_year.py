"""Developer experiment: train on all counties' 2019 labels, test on 2020 (the production scenario)."""
import pickle, time
from pathlib import Path
import numpy as np, pandas as pd
from sklearn.metrics import accuracy_score, f1_score
from frankenfields.classify import CropModel, SeasonalModel
import frankenfields.classify as C
from frankenfields.config import PATTERNS, Params, Settings
from frankenfields.features import FEATURES, NDVI_COLS, NDMI_COLS
from frankenfields.labels import clean_by_template, map_fractions, sample_per_class, weak_labels
from frankenfields.pipeline import parcelize
from frankenfields.regions import get_county
from frankenfields.runlog import RunLog
from frankenfields.validate import area_comparison, reference_labels
s, p = Settings.load(), Params()
CODES = ["130182", "130183", "130181"]
BASE = NDVI_COLS + NDMI_COLS

def table(code, year):
    f = Path(f"/tmp/ff_tab_{code}_{year}.pkl")
    if f.exists(): return pickle.loads(f.read_bytes())
    c = get_county(code, s); pz = parcelize(c, year, p, s, RunLog()); fr = map_fractions(pz.labels, pz.grid, len(pz.table), s, year, RunLog())
    t = pz.table.join(fr); f.write_bytes(pickle.dumps(t)); return t

def add_anom(t):
    t = t.copy(); med = t.loc[t.is_cropland, BASE].median()
    for col in BASE: t["a_" + col] = t[col] - med[col]
    return t

ANOM = ["a_" + c for c in BASE]
tabs = {(c, y): add_anom(table(c, y)) for c in CODES for y in (2019, 2020)}
print("tables ready", flush=True)
train = []
for c in CODES:
    t = tabs[(c, 2019)]; lab = weak_labels(t, t, t.is_cropland, p); d = t.assign(label=lab)[lab.notna()]
    d, _ = clean_by_template(d, "label", NDVI_COLS); train.append(sample_per_class(d, "label", 300, 0).assign(code=c))
train = pd.concat(train); print("train", train.label.value_counts().to_dict(), flush=True)

variants = {
    "raw": (FEATURES, None),
    "anom": (ANOM + ["ndvi_spring_max", "ndvi_summer_max"], None),
    "raw+anom": (FEATURES + ANOM, None),
}
rows = []
for vname, (feats, _) in variants.items():
    for mname in ("4-class", "seasonal"):
        if mname == "seasonal":
            C.WINTER = [f for f in feats if any(m in f for m in ("mar", "apr", "may", "jun", "spring"))]
            C.SUMMER = [f for f in feats if any(m in f for m in ("jun", "jul", "aug", "sep", "summer"))]
            m = SeasonalModel().fit(train, train.label)
        else:
            m = CropModel().fit(train[feats], train.label)
        for c in CODES:
            t = tabs[(c, 2020)]; crop = t[t.is_cropland]
            ref = reference_labels(t, t.is_cropland, p).reindex(crop.index); ev = ref.notna()
            P = m.predict_proba(crop if mname == "seasonal" else crop[feats]); yhat = P.idxmax(axis=1)
            area = area_comparison(t, t, yhat).set_index("crop")["difference_pct"].to_dict()
            rows.append({"features": vname, "model": mname, "test": c, "OA": round(accuracy_score(ref[ev], yhat[ev]), 3),
                         "mF1": round(f1_score(ref[ev], yhat[ev], average="macro"), 3),
                         "dWheat%": area["winter_wheat"], "dMaize%": area["maize"], "dDouble%": area["wheat_maize_double_crop"]})
            print(rows[-1], flush=True)
df = pd.DataFrame(rows); df.to_csv("/tmp/ff_leave_year.csv", index=False)
print(df.to_string(index=False))
print(df.groupby(["features", "model"])[["OA", "mF1"]].mean().round(3))
print(df.assign(absW=df["dWheat%"].abs(), absM=df["dMaize%"].abs()).groupby(["features", "model"])[["absW", "absM"]].mean().round(1))
