"""Province overview: 2020 wheat / maize / double-crop area per county from the historical maps.

Writes data/demo/hebei_county_map_stats_2020.csv (derived statistics only, no raster data).
"""
import time

import numpy as np
import pandas as pd
import rasterio
from rasterio.enums import Resampling
from rasterio.features import rasterize
from rasterio.vrt import WarpedVRT
from rasterio.windows import Window

from frankenfields.config import DEMO_DIR, Settings
from frankenfields.labels import maize_path, wheat_path
from frankenfields.regions import load_counties

YEAR = 2020
s = Settings.load()
counties = load_counties(s).reset_index(drop=True)
t0 = time.time()
with rasterio.open(maize_path(s, YEAR)) as m, rasterio.open(wheat_path(s, YEAR)) as w:
    g = counties.to_crs(m.crs)
    vrt = WarpedVRT(w, crs=m.crs, transform=m.transform, width=m.width, height=m.height, resampling=Resampling.nearest)
    shapes = [(geom, i + 1) for i, geom in enumerate(g.geometry)]
    n = len(g)
    acc = np.zeros((4, n + 1), dtype=np.int64)
    for r0 in range(0, m.height, 1024):
        h = min(1024, m.height - r0)
        win = Window(0, r0, m.width, h)
        mz = m.read(1, window=win) == 1
        wh = vrt.read(1, window=win) == 1
        zid = rasterize(shapes, out_shape=(h, m.width), transform=m.window_transform(win), fill=0, dtype="int32")
        for k, arr in enumerate((np.ones_like(mz), mz, wh, mz & wh)):
            acc[k] += np.bincount(zid[arr], minlength=n + 1)
ha = 0.09
out = counties[["code", "name_en", "city_en", "zone", "zone_name", "area_km2"]].copy()
out["maize_ha"] = acc[1, 1:] * ha
out["wheat_ha"] = acc[2, 1:] * ha
out["wheat_and_maize_ha"] = acc[3, 1:] * ha
out["maize_after_wheat_pct"] = np.where(out.maize_ha > 0, 100 * out.wheat_and_maize_ha / out.maize_ha.clip(lower=1e-9), 0)
out = out.round(1)
dst = DEMO_DIR / f"hebei_county_map_stats_{YEAR}.csv"
dst.parent.mkdir(parents=True, exist_ok=True)
out.to_csv(dst, index=False)
print(f"wrote {dst} in {time.time() - t0:.0f}s; totals: wheat {out.wheat_ha.sum()/1e3:,.0f} kha, maize {out.maize_ha.sum()/1e3:,.0f} kha")
north = out[out.zone == "north"].sort_values("maize_ha", ascending=False)
print(north.head(8)[["code", "name_en", "area_km2", "maize_ha", "wheat_ha", "maize_after_wheat_pct"]].to_string(index=False))
plain = out[out.code.isin(["130182", "130183", "130181"])]
print(plain[["code", "name_en", "area_km2", "maize_ha", "wheat_ha", "wheat_and_maize_ha", "maize_after_wheat_pct"]].to_string(index=False))
