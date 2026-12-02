"""Target grid for a run and helpers to warp any raster onto it."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import rasterio
from affine import Affine
from pyproj import CRS, Transformer
from rasterio.enums import Resampling
from rasterio.features import rasterize
from rasterio.vrt import WarpedVRT
from shapely.geometry import mapping
import shapely


@dataclass(frozen=True)
class Grid:
    crs: CRS
    transform: Affine
    width: int
    height: int

    @property
    def res(self) -> float:
        return self.transform.a

    @property
    def shape(self) -> tuple[int, int]:
        return (self.height, self.width)

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        left, top = self.transform.c, self.transform.f
        return (left, top - self.height * self.res, left + self.width * self.res, top)

    def to_dict(self) -> dict:
        return {"crs": self.crs.to_string(), "transform": list(self.transform)[:6], "width": self.width, "height": self.height}

    @classmethod
    def from_dict(cls, d: dict) -> "Grid":
        return cls(CRS.from_user_input(d["crs"]), Affine(*d["transform"]), int(d["width"]), int(d["height"]))


def reproject_geom(geom, src, dst):
    t = Transformer.from_crs(src, dst, always_xy=True)
    return shapely.transform(geom, lambda xy: np.column_stack(t.transform(xy[:, 0], xy[:, 1])))


def utm_crs_for(lon: float, lat: float) -> CRS:
    zone = int(math.floor((lon + 180.0) / 6.0)) + 1
    return CRS.from_epsg((32600 if lat >= 0 else 32700) + zone)


def make_grid(geom_wgs84, res: float = 10.0, pad: int = 2) -> Grid:
    """Grid in the UTM zone of the geometry centroid, bounds snapped to `res`."""
    c = geom_wgs84.centroid
    crs = utm_crs_for(c.x, c.y)
    minx, miny, maxx, maxy = reproject_geom(geom_wgs84, "EPSG:4326", crs).bounds
    minx = math.floor(minx / res) * res - pad * res
    miny = math.floor(miny / res) * res - pad * res
    maxx = math.ceil(maxx / res) * res + pad * res
    maxy = math.ceil(maxy / res) * res + pad * res
    width, height = int(round((maxx - minx) / res)), int(round((maxy - miny) / res))
    return Grid(crs, Affine(res, 0.0, minx, 0.0, -res, maxy), width, height)


def geom_to_grid_crs(geom_wgs84, grid: Grid):
    return reproject_geom(geom_wgs84, "EPSG:4326", grid.crs)


def geometry_mask(geom_wgs84, grid: Grid) -> np.ndarray:
    """True inside the geometry."""
    g = geom_to_grid_crs(geom_wgs84, grid)
    return rasterize([(mapping(g), 1)], out_shape=grid.shape, transform=grid.transform, fill=0, dtype="uint8").astype(bool)


def warp_to_grid(
    src: str | rasterio.io.DatasetReader,
    grid: Grid,
    resampling: Resampling = Resampling.nearest,
    band: int = 1,
    src_nodata: float | None = None,
    dtype: str | None = None,
) -> np.ndarray:
    """Read `src` onto `grid`. The source CRS is always taken from the file itself."""
    own = isinstance(src, str)
    ds = rasterio.open(src) if own else src
    try:
        kw = {"crs": grid.crs, "transform": grid.transform, "width": grid.width, "height": grid.height, "resampling": resampling}
        if src_nodata is not None:
            kw["src_nodata"] = src_nodata
            kw["nodata"] = src_nodata
        with WarpedVRT(ds, **kw) as vrt:
            arr = vrt.read(band)
        return arr.astype(dtype) if dtype else arr
    finally:
        if own:
            ds.close()


def pixel_area_ha(grid: Grid) -> float:
    return grid.res * grid.res / 10_000.0
