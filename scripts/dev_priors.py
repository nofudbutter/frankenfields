"""Developer check: class templates and area estimates under different prior strategies (2020, Gaocheng)."""
import numpy as np, pandas as pd
from frankenfields.config import PATTERNS, Params, Settings
from frankenfields.features import FEATURES, NDVI_COLS, NDMI_COLS
from frankenfields.labels import clean_by_template, map_fractions, sample_per_class, weak_labels
from frankenfields.pipeline import parcelize
from frankenfields.classify import CropModel
from frankenfields.regions import get_county
from frankenfields.runlog import RunLog
pd.set_option("display.width", 220)
s, p = Settings.load(), Params(); log = RunLog()
c = get_county("130182", s); pz = parcelize(c, 2020, p, s, log)
fr = map_fractions(pz.labels, pz.grid, len(pz.table), s, 2020, log)
tab = pz.table.join(fr); crop = tab[tab.is_cropland]
# map-based area "truth" over cropland parcels
a = crop.area_ha; w = crop.wheat_frac; m = crop.maize_frac
both = np.minimum(w, m)
truth = {"wheat_maize": (a*both).sum(), "wheat_single": (a*(w-both)).sum(), "maize_single": (a*(m-both)).sum()}
truth["other_crop"] = a.sum() - sum(truth.values())
tot = a.sum(); print("map-based cropland shares:", {k: round(v/tot, 3) for k, v in truth.items()}, f"cropland {tot:,.0f} ha")
lab = weak_labels(fr, pz.table, pz.table.is_cropland, p); df = tab.assign(label=lab)[lab.notna()]
print("\nmedian NDVI curves of raw weak labels:")
print(df.groupby("label")[NDVI_COLS].median().round(2))
print("\nmedian NDMI curves:"); print(df.groupby("label")[NDMI_COLS].median().round(2))
clean, _ = clean_by_template(df, "label", NDVI_COLS)
def shares(pred_p):
    yhat = pred_p.idxmax(axis=1)
    return {k: round(float(a[yhat == k].sum() / tot), 3) for k in PATTERNS}
def em_adjust(P, prior_train, iters=50):
    pi = prior_train.copy()
    for _ in range(iters):
        Q = P * (pi / prior_train); Q = Q.div(Q.sum(axis=1), axis=0)
        pi_new = Q.mul(a, axis=0).sum() / a.sum()
        if np.abs(pi_new - pi).max() < 1e-4: pi = pi_new; break
        pi = pi_new
    return Q, pi
for name, pool, mode in [("raw labels, balanced", df, "bal"), ("template-clean, balanced", clean, "bal"), ("template-clean, natural", clean, "nat")]:
    if mode == "bal":
        tr = sample_per_class(pool, "label", 400, 0)
    else:
        tr = pool.groupby("label", group_keys=False).apply(lambda g: g.sample(min(len(g), max(60, int(1600 * len(g) / len(pool)))), random_state=0))
    mdl = CropModel().fit(tr[FEATURES], tr.label)
    P = mdl.predict_proba(crop[FEATURES])
    prior_train = tr.label.value_counts(normalize=True).reindex(PATTERNS).fillna(1e-6)
    Q, pi = em_adjust(P, prior_train)
    print(f"\n{name}: train {tr.label.value_counts().to_dict()}")
    print("   argmax shares      :", shares(P))
    print("   EM prior-adjusted  :", shares(Q), "| EM prior", pi.round(3).to_dict())
