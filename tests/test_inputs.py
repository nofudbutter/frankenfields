"""Input inspection reports problems instead of failing silently (Requirement 1.2)."""

from pathlib import Path

import geopandas as gpd
import pytest
from shapely.geometry import box

from frankenfields.config import Settings
from frankenfields.inputs import InputError, inspect_inputs, inspect_raster, inspect_shapefile, require_ok


def _write_county_layer(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    g = gpd.GeoDataFrame({"ctycode": ["130182000000"], "ctyname": ["x"]}, geometry=[box(114.6, 37.9, 115.0, 38.2)], crs=4326)
    path = folder / "counties.shp"
    g.to_file(path)
    return path


def test_complete_shapefile_ok(tmp_path):
    rec = inspect_shapefile(_write_county_layer(tmp_path / "zone"), "county boundaries")
    assert rec.status == "ok" and "EPSG:4326" in rec.crs


def test_missing_sidecar_is_named(tmp_path):
    shp = _write_county_layer(tmp_path / "zone")
    shp.with_suffix(".dbf").unlink()
    rec = inspect_shapefile(shp, "county boundaries")
    assert rec.status == "error" and ".dbf" in rec.message


def test_unreadable_raster_reports_reason(tmp_path):
    bad = tmp_path / "broken.tif"
    bad.write_bytes(b"not a tiff")
    rec = inspect_raster(str(bad), bad.name, "maize map 2020", "GeoTIFF", None, None)
    assert rec.status == "error" and "cannot open" in rec.message


def test_rar_only_maize_folder_explains_extraction(tmp_path):
    maize = tmp_path / "maize"
    maize.mkdir()
    (tmp_path / "maize_dataset.rar").write_bytes(b"Rar!")
    s = Settings(boundary_dir=None, wheat_zip=None, maize_dir=maize, cache_dir=tmp_path / "c")
    recs = inspect_inputs(s, None, years=(2020,), check_network=False)
    rec = [r for r in recs if r.role == "maize map 2020"][0]
    assert rec.status == "error" and "extract" in rec.message
    with pytest.raises(InputError):
        require_ok(recs, ("maize map",))
