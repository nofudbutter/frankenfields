"""Developer experiment 2: cleaned wheat_single labels; train 2019 (3 counties), test 2020 (subsampled)."""
import pickle, time
import numpy as np, pandas as pd
from sklearn.metrics import accuracy_score, f1_score
from frankenfields.classify import CropModel
from frankenfields.config import PATTERNS, Params
from frankenfields.features import FEATURES, NDVI_COLS, NDMI_COLS, add_anomalies, ANOM_COLS
from frankenfields.labels import clean_by_template, sample_per_class
from frankenfields.validate import reference_labels
p = Params(); CODES = ["130182", "130183", "130181"]
def tab(c, y):
    t = pickle.load(open(f"/tmp/ff_tab_{c}_{y}.pkl", "rb")); return add_anomalies(t, t.is_cropland)
def labels(t, summer_rule):
    w, m = t.wheat_frac, t.maize_frac; sp, su = t.ndvi_spring_max, t.ndvi_summer_max
    lab = pd.Series(np.nan, index=t.index, dtype=object)
    lab[(w >= .8) & (m >= .8) & (sp >= .5) & (su >= .5)] = "wheat_maize"
    lab[(m >= .8) & (w <= .1) & (su >= .5) & (sp < .4)] = "maize_single"
    ws = (w >= .8) & (m <= .1) & (sp >= .5)
    if summer_rule: ws &= su < 0.6
    lab[ws] = "wheat_single"
    lab[(w <= .05) & (m <= .05)] = "other_crop"
    lab[~t.is_cropland] = np.nan
    return lab
rng = np.random.default_rng(0); rows = []
for rule in (False, True):
    tr = []
    for c in CODES:
        t = tab(c, 2019); d = t.assign(label=labels(t, rule)); d = d[d.label.notna()]
        d, _ = clean_by_template(d, "label", NDVI_COLS); tr.append(sample_per_class(d, "label", 300, 0))
    tr = pd.concat(tr); print("rule", rule, tr.label.value_counts().to_dict(), flush=True)
    for fs_name, fs in (("raw", FEATURES), ("raw+anom", FEATURES + ANOM_COLS)):
        m = CropModel().fit(tr[fs], tr.label)
        for c in CODES:
            t = tab(c, 2020); crop = t[t.is_cropland]
            idx = rng.choice(len(crop), size=min(6000, len(crop)), replace=False); sub = crop.iloc[idx]
            yhat = m.predict_proba(sub[fs]).idxmax(axis=1)
            ref = reference_labels(sub, sub.is_cropland, p); ev = ref.notna()
            a = sub.area_ha; scale = crop.area_ha.sum() / a.sum()
            mw = (crop.area_ha * crop.wheat_frac).sum(); mm = (crop.area_ha * crop.maize_frac).sum()
            pw = a[yhat.isin(["wheat_maize", "wheat_single"])].sum() * scale; pm = a[yhat.isin(["wheat_maize", "maize_single"])].sum() * scale
            rows.append({"rule": rule, "fs": fs_name, "test": c, "OA_map": round(accuracy_score(ref[ev], yhat[ev]), 3),
                         "dWheat%": round(100 * (pw - mw) / mw, 1), "dMaize%": round(100 * (pm - mm) / mm, 1),
                         "pred_wheat_single_share": round(float(a[yhat == "wheat_single"].sum() / a.sum()), 3)})
            print(rows[-1], flush=True)
df = pd.DataFrame(rows); print(df.to_string(index=False))
