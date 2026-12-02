"""Pre-fetch monthly Sentinel-2 composites for several (county, season) pairs into the cache.

Usage: python scripts/fetch_imagery.py 130182:2026 130182:2019 ...
"""
import sys
import time

from frankenfields.config import Params, Settings
from frankenfields.grid import geometry_mask, make_grid
from frankenfields.imagery import build_composites
from frankenfields.regions import get_county
from frankenfields.runlog import RunLog

s = Settings.load()
params = Params(workers=32)
for pair in sys.argv[1:]:
    code, year = pair.split(":")
    c = get_county(code, s)
    grid = make_grid(c.geometry, params.resolution)
    cache = s.cache_dir / f"s2_{code}_{year}_{grid.res:.0f}m.npz"
    if cache.exists():
        print(f"== {pair} cached", flush=True)
        continue
    t = time.time()
    print(f"== {pair} {c.name_en} {grid.shape}", flush=True)
    log = RunLog(on_event=lambda e: print(f"   [{e.status}] {e.message}", flush=True))
    try:
        build_composites(grid, tuple(c.geometry.bounds), int(year), params, log, geometry_mask(c.geometry, grid), cache)
    except Exception as exc:  # noqa: BLE001
        print(f"   FAILED {pair}: {exc}", flush=True)
    print(f"== {pair} done in {time.time() - t:.0f}s", flush=True)
