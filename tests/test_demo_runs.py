"""Bundled demo runs: the committed CSVs must equal the tables rebuilt from the parcels (Requirement 4.3)."""

import numpy as np
import pandas as pd
import pytest

from frankenfields.config import DEMO_DIR, NON_CROPLAND, PATTERNS, UNCLASSIFIED
from frankenfields.pipeline import load_run
from frankenfields.report import crop_table, pattern_table
from frankenfields.store import rethreshold

RUNS = sorted(p.parent for p in DEMO_DIR.glob("*/*/meta.json"))


@pytest.mark.skipif(not RUNS, reason="no bundled demo runs")
@pytest.mark.parametrize("run_dir", RUNS, ids=lambda p: f"{p.parent.name}-{p.name}")
def test_csv_matches_parcels(run_dir):
    run = load_run(run_dir)
    for rebuilt, saved in ((pattern_table(run.parcels), run.patterns), (crop_table(run.parcels), run.crops)):
        assert list(rebuilt.columns) == list(saved.columns)
        num = [c for c in rebuilt.columns if rebuilt[c].dtype.kind in "fi"]
        np.testing.assert_allclose(rebuilt[num].to_numpy(float), saved[num].to_numpy(float), atol=0.006)


@pytest.mark.skipif(not RUNS, reason="no bundled demo runs")
@pytest.mark.parametrize("run_dir", RUNS, ids=lambda p: f"{p.parent.name}-{p.name}")
def test_parcels_are_consistent(run_dir):
    run = load_run(run_dir)
    p = run.parcels
    assert p["parcel_id"].is_unique
    assert (p["area_ha"] > 0).all()
    crop = p[p["pattern"] != NON_CROPLAND]
    assert crop.geometry.notna().all()
    probs = crop[[f"p_{c}" for c in PATTERNS]].to_numpy(float)
    np.testing.assert_allclose(probs.sum(axis=1), 1.0, atol=1e-3)
    thr = float(run.meta["params"]["threshold"])
    assert (crop.loc[crop["pattern"] != UNCLASSIFIED, "confidence"] >= thr - 1e-6).all()
    assert (crop.loc[crop["pattern"] == UNCLASSIFIED, "confidence"] < thr + 1e-6).all()
    # re-thresholding at the saved threshold changes nothing
    same = rethreshold(p, thr)
    assert (same["pattern"] == p["pattern"]).all()
