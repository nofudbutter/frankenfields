"""Developer check: build composites for one county and season, print the run log."""
import sys, time
from frankenfields.config import Params, Settings
from frankenfields.regions import get_county
from frankenfields.grid import make_grid, geometry_mask
from frankenfields.imagery import build_composites
from frankenfields.runlog import RunLog

code, year = sys.argv[1], int(sys.argv[2])
s = Settings.load()
c = get_county(code, s)
grid = make_grid(c.geometry, 10.0)
inside = geometry_mask(c.geometry, grid)
log = RunLog(on_event=lambda e: print(f"[{e.status}] {e.step}: {e.message}", flush=True))
print(c.name_en, grid.crs, grid.shape, f"{grid.width * grid.height / 1e6:.1f} Mpx", flush=True)
t = time.time()
comp = build_composites(grid, tuple(c.geometry.bounds), year, Params(), log, inside, s.cache_dir / f"s2_{code}_{year}_10m.npz")
print(f"done in {time.time() - t:.0f}s")
