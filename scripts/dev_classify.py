"""Developer check: weak labels -> template filter -> spatial-block CV with TabPFN vs HGB."""
import sys, time
import numpy as np, pandas as pd
from sklearn.metrics import accuracy_score, f1_score, confusion_matrix
from frankenfields.config import PATTERNS, Params, Settings
from frankenfields.features import FEATURES, NDVI_COLS
from frankenfields.labels import clean_by_template, describe_labels, map_fractions, sample_per_class, weak_labels
from frankenfields.pipeline import parcelize
from frankenfields.classify import CropModel
from frankenfields.regions import get_county
from frankenfields.runlog import RunLog

code, year = sys.argv[1], int(sys.argv[2])
s, p = Settings.load(), Params()
log = RunLog()
c = get_county(code, s)
pz = parcelize(c, year, p, s, log)
fr = map_fractions(pz.labels, pz.grid, len(pz.table), s, year, log)
df = pz.table.join(fr); df["label"] = weak_labels(fr, pz.table, pz.table.is_cropland, p)
df = df[df.label.notna()]
print("raw labels:", describe_labels(df.label))
clean, removed = clean_by_template(df, "label", NDVI_COLS)
print("removed by template filter:", removed, "| remaining:", describe_labels(clean.label))
# spatial blocks of ~5 km from parcel centroids (pixel coordinates of the label raster)
rows, cols = np.indices(pz.labels.shape)
n = len(pz.table)
cy = np.bincount(pz.labels.ravel(), weights=rows.ravel(), minlength=n+1)[1:] / np.maximum(np.bincount(pz.labels.ravel(), minlength=n+1)[1:], 1)
cx = np.bincount(pz.labels.ravel(), weights=cols.ravel(), minlength=n+1)[1:] / np.maximum(np.bincount(pz.labels.ravel(), minlength=n+1)[1:], 1)
blk = pd.Series((cy // 500).astype(int) * 1000 + (cx // 500).astype(int), index=pz.table.index)
clean = clean.assign(block=blk.reindex(clean.index))
ublocks = clean.block.unique(); rng = np.random.default_rng(0); rng.shuffle(ublocks)
test_blocks = set(ublocks[: len(ublocks)//4])
te = clean[clean.block.isin(test_blocks)]; tr = clean[~clean.block.isin(test_blocks)]
tr = sample_per_class(tr, "label", 400, 0)
print(f"train {len(tr)} {describe_labels(tr.label)} | test {len(te)}")
for prefer in ("tabpfn", "hgb"):
    t = time.time(); m = CropModel(prefer=prefer).fit(tr[FEATURES], tr.label)
    pr = m.predict_proba(te[FEATURES]); yhat = pr.idxmax(axis=1)
    print(f"{m.name}: OA {accuracy_score(te.label, yhat):.3f}  macroF1 {f1_score(te.label, yhat, average='macro'):.3f}  ({time.time()-t:.0f}s)")
    print("  per-class F1:", dict(zip(PATTERNS, f1_score(te.label, yhat, labels=PATTERNS, average=None).round(3))))
    print(pd.DataFrame(confusion_matrix(te.label, yhat, labels=PATTERNS), index=PATTERNS, columns=PATTERNS))
# timing of a full-county prediction with TabPFN
crop = pz.table[pz.table.is_cropland]
m = CropModel(prefer="tabpfn").fit(tr[FEATURES], tr.label)
t = time.time(); pr = m.predict_proba(crop[FEATURES]); dt = time.time() - t
print(f"TabPFN predicted {len(crop):,} cropland parcels in {dt:.0f}s ({len(crop)/dt:.0f}/s)")
print("predicted pattern shares (area):", (crop.area_ha.groupby(pr.idxmax(axis=1)).sum() / crop.area_ha.sum()).round(3).to_dict())
