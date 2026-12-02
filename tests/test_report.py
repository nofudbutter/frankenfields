"""Report math, including property-based tests (Requirement 4)."""

import numpy as np
import pandas as pd
from hypothesis import given, settings, strategies as st

from frankenfields.classify import apply_threshold
from frankenfields.config import CROPS, NON_CROPLAND, PATTERNS, REPORT_PATTERNS, UNCLASSIFIED
from frankenfields.report import crop_table, pattern_table, read_csv, round_shares, write_csv

ALL_LABELS = REPORT_PATTERNS + [NON_CROPLAND]

parcel_tables = st.lists(
    st.tuples(st.sampled_from(ALL_LABELS), st.floats(min_value=0.3, max_value=500.0, allow_nan=False)),
    min_size=1, max_size=300,
).map(lambda rows: pd.DataFrame({"pattern": [r[0] for r in rows], "area_ha": [r[1] for r in rows]}))


def body(table: pd.DataFrame) -> pd.DataFrame:
    return table[table.iloc[:, 0] != "total"]


@settings(max_examples=200, deadline=None)
@given(parcel_tables)
def test_shares_sum_to_100(parcels):
    for table, col, area in ((pattern_table(parcels), "share_of_cropland_pct", "area_ha"),
                             (crop_table(parcels), "share_of_sown_area_pct", "sown_area_ha")):
        b = body(table)
        if b[area].sum() > 0:
            assert abs(b[col].sum() - 100.0) <= 0.01
        else:
            assert (b[col] == 0).all()


@settings(max_examples=200, deadline=None)
@given(parcel_tables)
def test_crop_sown_area_equals_pattern_land_area(parcels):
    pt = pattern_table(parcels).set_index("pattern")
    ct = crop_table(parcels).set_index("crop")
    for crop, pats in CROPS.items():
        expected = parcels[parcels.pattern.isin(pats)].area_ha.sum()
        assert abs(ct.loc[crop, "sown_area_ha"] - expected) <= 0.05 + 1e-9
        assert ct.loc[crop, "parcel_count"] == int(parcels.pattern.isin(pats).sum())
    # double-cropped land counts twice in sown area, once in land area
    assert ct.loc["winter_wheat", "sown_area_ha"] + ct.loc["summer_maize", "sown_area_ha"] >= pt.loc["wheat_maize", "area_ha"]
    assert pt.loc["total", "parcel_count"] == int((parcels.pattern != NON_CROPLAND).sum())


@settings(max_examples=60, deadline=None)
@given(parcel_tables)
def test_csv_round_trip_matches_app_table(tmp_path_factory, parcels):
    tmp = tmp_path_factory.mktemp("csv")
    for name, table in (("p.csv", pattern_table(parcels)), ("c.csv", crop_table(parcels))):
        back = read_csv(write_csv(table, tmp / name))
        assert list(back.columns) == list(table.columns)
        for col in table.columns:
            if table[col].dtype.kind in "fi":
                np.testing.assert_allclose(back[col].to_numpy(float), table[col].to_numpy(float), atol=1e-9)
            else:
                assert back[col].astype(str).tolist() == table[col].astype(str).tolist()


probas = st.integers(min_value=1, max_value=60).flatmap(
    lambda n: st.lists(st.lists(st.floats(0.0, 1.0, allow_nan=False), min_size=4, max_size=4), min_size=n, max_size=n)
)


@settings(max_examples=150, deadline=None)
@given(probas, st.floats(0.0, 1.0), st.floats(0.0, 1.0))
def test_threshold_monotonic(rows, t1, t2):
    p = pd.DataFrame(np.array(rows) + 1e-6, columns=PATTERNS)
    p = p.div(p.sum(axis=1), axis=0)
    lo, hi = sorted((t1, t2))
    unc_lo = (apply_threshold(p, lo)[0] == UNCLASSIFIED).sum()
    unc_hi = (apply_threshold(p, hi)[0] == UNCLASSIFIED).sum()
    assert unc_hi >= unc_lo


def test_round_shares_exact():
    s = round_shares(np.array([1.0, 1.0, 1.0]))
    assert abs(s.sum() - 100.0) < 1e-9 and s.max() - s.min() <= 0.011


def test_example_report():
    parcels = pd.DataFrame({"pattern": ["wheat_maize", "wheat_maize", "maize_single", "wheat_single", "other_crop",
                                        UNCLASSIFIED, NON_CROPLAND],
                            "area_ha": [10.0, 30.0, 20.0, 10.0, 25.0, 5.0, 99.0]})
    ct = crop_table(parcels).set_index("crop")
    assert ct.loc["winter_wheat", "sown_area_ha"] == 50.0
    assert ct.loc["summer_maize", "sown_area_ha"] == 40.0
    assert ct.loc["single_season_maize", "sown_area_ha"] == 20.0
    assert ct.loc["total", "sown_area_ha"] == 135.0
    pt = pattern_table(parcels).set_index("pattern")
    assert pt.loc["total", "area_ha"] == 100.0  # non-cropland excluded
    assert pt.loc[UNCLASSIFIED, "share_of_cropland_pct"] == 5.0
