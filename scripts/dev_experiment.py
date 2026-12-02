"""Developer experiment: training-set design on the 2019 -> 2020 Gaocheng test."""
import json, time
import numpy as np, pandas as pd
from sklearn.metrics import accuracy_score, f1_score
from frankenfields.classify import CropModel
from frankenfields.config import PATTERNS, Params, Settings
from frankenfields.features import FEATURES, NDVI_COLS
from frankenfields.labels import clean_by_template, map_fractions, sample_per_class, weak_labels
from frankenfields.pipeline import parcelize
from frankenfields.regions import get_county
from frankenfields.runlog import RunLog
from frankenfields.validate import area_comparison, reference_labels

s, p = Settings.load(), Params(); log = RunLog(); c = get_county("130182", s)
pz19 = parcelize(c, 2019, p, s, log); fr19 = map_fractions(pz19.labels, pz19.grid, len(pz19.table), s, 2019, log)
d19 = pz19.table.join(fr19); d19["label"] = weak_labels(fr19, pz19.table, pz19.table.is_cropland, p); d19 = d19[d19.label.notna()]
clean19, removed = clean_by_template(d19, "label", NDVI_COLS)
print("2019 raw", d19.label.value_counts().to_dict(), "| clean", clean19.label.value_counts().to_dict(), flush=True)
pz20 = parcelize(c, 2020, p, s, log); fr20 = map_fractions(pz20.labels, pz20.grid, len(pz20.table), s, 2020, log)
crop = pz20.table[pz20.table.is_cropland]; ref = reference_labels(fr20, pz20.table.is_cropland, p).reindex(crop.index); ev = ref.notna()

def natural(pool, total=1600, floor=60):
    return pool.groupby("label", group_keys=False)[pool.columns].apply(lambda g: g.sample(min(len(g), max(floor, int(total * len(g) / len(pool)))), random_state=0))

def em(P, prior_train, w):
    pi = prior_train.copy()
    for _ in range(100):
        Q = P * (pi / prior_train); Q = Q.div(Q.sum(axis=1), axis=0)
        new = Q.mul(w, axis=0).sum() / w.sum()
        if (new - pi).abs().max() < 1e-5: break
        pi = new
    return Q

rows = []
for name, pool, design in [("raw-balanced", d19, "bal"), ("clean-balanced", clean19, "bal"), ("clean-natural", clean19, "nat"), ("raw-natural", d19, "nat")]:
    tr = sample_per_class(pool, "label", 400, 0) if design == "bal" else natural(pool)
    t = time.time(); m = CropModel().fit(tr[FEATURES], tr.label); P = m.predict_proba(crop[FEATURES])
    prior = tr.label.value_counts(normalize=True).reindex(PATTERNS).fillna(1e-6)
    for adj in ("none", "em"):
        Q = P if adj == "none" else em(P, prior, crop.area_ha)
        yhat = Q.idxmax(axis=1)
        area = area_comparison(pz20.table, fr20, yhat).set_index("crop")["difference_pct"].to_dict()
        rows.append({"design": name, "prior": adj, "n_train": len(tr), "OA": round(accuracy_score(ref[ev], yhat[ev]), 3),
                     "macroF1": round(f1_score(ref[ev], yhat[ev], average="macro"), 3),
                     **{f"F1_{k}": round(v, 3) for k, v in zip(PATTERNS, f1_score(ref[ev], yhat[ev], labels=PATTERNS, average=None))},
                     **{f"dA_{k}%": round(v, 1) for k, v in area.items()}, "s": round(time.time() - t)})
        print(rows[-1], flush=True)
pd.DataFrame(rows).to_csv("/tmp/ff_experiment.csv", index=False)
print(pd.DataFrame(rows).to_string(index=False))
