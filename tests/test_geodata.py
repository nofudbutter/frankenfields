"""Geodata handling: CRS traps, offsets, duplicates, zonal statistics (Requirements 1-2)."""

import numpy as np
from hypothesis import given, settings, strategies as st
from pyproj import CRS, Transformer
from shapely.geometry import box

from frankenfields.grid import geometry_mask, make_grid
from frankenfields.imagery import Scene, AssetRef, dedupe, scale_offset, select_dates
from frankenfields.inputs import crs_difference
from frankenfields.parcels import zonal_mean
from frankenfields.regions import english_name

ALBERS_47 = CRS.from_proj4("+proj=aea +lat_0=0 +lon_0=105 +lat_1=25 +lat_2=47 +datum=WGS84 +units=m")
ALBERS_48 = CRS.from_proj4("+proj=aea +lat_0=0 +lon_0=105 +lat_1=25 +lat_2=48 +datum=WGS84 +units=m")


def test_albers_variants_are_detected_and_matter():
    assert crs_difference(ALBERS_47, ALBERS_48) != ""
    assert "lat_2" in crs_difference(ALBERS_47, ALBERS_48)
    assert crs_difference(ALBERS_47, ALBERS_47) == ""
    # same lon/lat lands 2+ km apart if the two definitions were mixed up (Shijiazhuang)
    a = Transformer.from_crs(4326, ALBERS_47, always_xy=True).transform(114.5, 38.0)
    b = Transformer.from_crs(4326, ALBERS_48, always_xy=True).transform(114.5, 38.0)
    assert np.hypot(a[0] - b[0], a[1] - b[1]) > 1500


def test_scale_offset_rules():
    meta = {"raster:bands": [{"scale": 0.0001, "offset": -0.1}]}
    # Earth Search harmonized the DNs: its flag wins over the stale raster:bands offset
    assert scale_offset(meta, "05.00", "red", offset_applied=True) == (0.0001, 0.0)
    # raw new-baseline data without a catalog flag: offset from metadata or from the baseline
    assert scale_offset(meta, "05.00", "red", offset_applied=None) == (0.0001, -0.1)
    assert scale_offset({}, "04.00", "nir", offset_applied=False) == (0.0001, -0.1)
    assert scale_offset({}, "02.09", "nir", offset_applied=False) == (0.0001, 0.0)
    assert scale_offset(meta, "05.00", "scl", offset_applied=True) == (1.0, 0.0)


def test_max_ndvi_composite_skips_hazy_and_missing():
    from frankenfields.imagery import max_ndvi_composite
    v = np.array([[[0.30, np.nan]], [[0.75, np.nan]], [[0.50, 0.2]]], dtype=np.float32)  # 3 dates, 1x2 px
    m = np.array([[[0.0, np.nan]], [[0.4, np.nan]], [[0.1, -0.1]]], dtype=np.float32)
    cv, cm = max_ndvi_composite(v, m)
    assert np.isclose(cv[0, 0], 0.75) and np.isclose(cm[0, 0], 0.4)  # NDMI from the same date
    assert np.isclose(cv[0, 1], 0.2) and np.isclose(cm[0, 1], -0.1)


def _scene(i, tile, date, cloud=1.0, baseline="05.00"):
    ref = AssetRef("x", 1e-4, 0.0)
    return Scene(i, date, tile, cloud, baseline, {b: ref for b in ("red", "nir", "swir16", "scl")})


def test_dedupe_keeps_newest_processing():
    s = [_scene("S2A_50SLH_20200512_0_L2A", "50SLH", "2020-05-12", baseline="02.09"),
         _scene("S2A_50SLH_20200512_1_L2A", "50SLH", "2020-05-12", baseline="05.00"),
         _scene("S2A_50SKH_20200512_0_L2A", "50SKH", "2020-05-12")]
    out = dedupe(s)
    assert len(out) == 2
    assert {x.id for x in out} == {"S2A_50SLH_20200512_1_L2A", "S2A_50SKH_20200512_0_L2A"}


def test_select_dates_prefers_clear_and_complete_dates():
    s = [_scene("a", "T1", "2020-04-02", 50), _scene("b", "T2", "2020-04-02", 50),
         _scene("c", "T1", "2020-04-12", 1), _scene("d", "T2", "2020-04-12", 3),
         _scene("e", "T1", "2020-04-22", 0)]  # clear but only one of two tiles
    chosen = select_dates(s, per_month=1)
    assert [x.id for x in chosen[4][0]] == ["c", "d"]


def test_grid_is_utm_and_snapped():
    g = make_grid(box(114.6, 37.9, 115.0, 38.2), 10.0)
    assert g.crs.to_epsg() == 32650
    assert g.transform.c % 10 == 0 and g.transform.f % 10 == 0
    m = geometry_mask(box(114.6, 37.9, 115.0, 38.2), g)
    area_km2 = m.sum() * 100 / 1e6
    assert 1000 < area_km2 < 1300  # ~0.4 x 0.3 degrees near 38N


@settings(max_examples=100, deadline=None)
@given(st.integers(1, 40), st.integers(5, 40), st.integers(5, 40), st.integers(0, 10_000))
def test_zonal_mean_matches_naive(n, h, w, seed):
    rng = np.random.default_rng(seed)
    labels = rng.integers(0, n + 1, size=(h, w)).astype(np.int32)
    values = rng.normal(size=(h, w)).astype(np.float32)
    values[rng.random((h, w)) < 0.2] = np.nan
    fast = zonal_mean(labels, values, n)
    for k in range(1, n + 1):
        sel = (labels == k) & np.isfinite(values)
        if sel.any():
            assert np.isclose(fast[k], values[sel].astype(np.float64).mean(), atol=1e-6)
        else:
            assert np.isnan(fast[k])


def test_english_names():
    assert english_name("\u85c1\u57ce\u5e02") == "Gaocheng City"
    assert english_name("\u4e30\u5b81\u6ee1\u65cf\u81ea\u6cbb\u53bf") == "Fengning Manchu Autonomous County"
    assert english_name("\u5cf0\u5cf0\u77ff\u533a") == "Fengfeng Mining District"
    assert english_name("\u6cca\u5934\u5e02", "130981") == "Botou City"
