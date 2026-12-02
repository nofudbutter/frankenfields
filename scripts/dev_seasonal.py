"""Developer experiment: 4-class model vs seasonal model on three cross-year/cross-county tests."""
import pickle, time
from pathlib import Path
import numpy as np, pandas as pd
from sklearn.metrics import accuracy_score, f1_score
from frankenfields.classify import CropModel, SeasonalModel
from frankenfields.config import PATTERNS, Params, Settings
from frankenfields.features import FEATURES
from frankenfields.labels import map_fractions
from frankenfields.pipeline import parcelize
from frankenfields.regions import get_county
from frankenfields.runlog import RunLog
from frankenfields.validate import area_comparison, reference_labels
s, p = Settings.load(), Params()
def test_table(code):
    f = Path(f"/tmp/ff_test_{code}_2020.pkl")
    if f.exists(): return pickle.loads(f.read_bytes())
    c = get_county(code, s); pz = parcelize(c, 2020, p, s, RunLog()); fr = map_fractions(pz.labels, pz.grid, len(pz.table), s, 2020, RunLog())
    out = (pz.table, fr); f.write_bytes(pickle.dumps(out)); return out
train_all = pd.read_parquet("data/demo/130182/training_samples.parquet")
train = train_all[train_all.year == 2019]
pool = pd.read_parquet("data/demo/training_pool.parquet")
print("train 2019:", train.label.value_counts().to_dict())
rows = []
for code in ["130182", "130183", "130181"]:
    table, fr = test_table(code)
    crop = table[table.is_cropland]; ref = reference_labels(fr, table.is_cropland, p).reindex(crop.index); ev = ref.notna()
    for name, Model in (("4-class", CropModel), ("seasonal", SeasonalModel)):
        t = time.time(); m = Model().fit(train[FEATURES], train.label); P = m.predict_proba(crop[FEATURES]); yhat = P.idxmax(axis=1)
        area = area_comparison(table, fr, yhat).set_index("crop")["difference_pct"].to_dict()
        rows.append({"test": code, "model": name, "OA": round(accuracy_score(ref[ev], yhat[ev]), 3), "macroF1": round(f1_score(ref[ev], yhat[ev], average="macro"), 3),
                     **{f"F1_{k}": round(v, 2) for k, v in zip(PATTERNS, f1_score(ref[ev], yhat[ev], labels=PATTERNS, average=None))},
                     "dWheat%": area["winter_wheat"], "dMaize%": area["maize"], "dDouble%": area["wheat_maize_double_crop"], "s": round(time.time() - t)})
        print(rows[-1], flush=True)
print(pd.DataFrame(rows).to_string(index=False))
