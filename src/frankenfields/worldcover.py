"""ESA WorldCover 2021 (v200) cropland mask from the public AWS bucket."""

from __future__ import annotations

import math

import numpy as np
import rasterio
from rasterio.enums import Resampling

from .grid import Grid, warp_to_grid
from .imagery import gdal_env

URL = "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_{tile}_Map.tif"
CROPLAND = 40


def tiles_for_bbox(bbox: tuple[float, float, float, float]) -> list[str]:
    """3x3 degree tiles named by their south-west corner, e.g. N36E114."""
    minx, miny, maxx, maxy = bbox
    tiles = []
    for lat in range(int(math.floor(miny / 3) * 3), int(math.floor(maxy / 3) * 3) + 1, 3):
        for lon in range(int(math.floor(minx / 3) * 3), int(math.floor(maxx / 3) * 3) + 1, 3):
            ns = f"N{lat:02d}" if lat >= 0 else f"S{-lat:02d}"
            ew = f"E{lon:03d}" if lon >= 0 else f"W{-lon:03d}"
            tiles.append(ns + ew)
    return tiles


def landcover(grid: Grid, bbox: tuple[float, float, float, float]) -> tuple[np.ndarray, list[str]]:
    """WorldCover class codes on the grid (0 = no data)."""
    out = np.zeros(grid.shape, dtype=np.uint8)
    urls = []
    with rasterio.Env(**gdal_env()):
        for tile in tiles_for_bbox(bbox):
            url = URL.format(tile=tile)
            arr = warp_to_grid(url, grid, Resampling.nearest, src_nodata=0)
            fill = (out == 0) & (arr > 0)
            out[fill] = arr[fill]
            urls.append(url)
    return out, urls
