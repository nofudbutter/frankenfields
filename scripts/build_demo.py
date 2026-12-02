"""Build the bundled demo under data/demo/ (needs the local crop maps and cached imagery).

Steps: per-county weak-label training samples -> pooled training set -> cross-year validations
-> analyses for the target season -> NDVI overlays -> simplified demo county boundaries.

Usage: python scripts/build_demo.py [--target 2026] [--skip-training] [--skip-validation] [--only 130182]
"""
import argparse
import time

import pandas as pd

from frankenfields.config import DEMO_DIR, PATTERNS, Params, Settings
from frankenfields.grid import geometry_mask, make_grid
from frankenfields.imagery import Composites
from frankenfields.overlay import ndvi_rgb_png
from frankenfields.pipeline import POOL_PATH, TRAIN_COLS, build_training, demo_dir, run_analysis
from frankenfields.regions import export_demo_boundaries, get_county
from frankenfields.runlog import RunLog
from frankenfields.validate import cross_year

TRAINING_YEARS = {"130182": (2019, 2020), "130183": (2019, 2020), "130181": (2019, 2020), "130706": (2020,)}
POOL_PER_CLASS = 500


def say(e):
    print(f"   [{e.status}] {e.step}: {e.message}", flush=True)


def pooled(frames: list[pd.DataFrame], per_class: int, seed: int) -> pd.DataFrame:
    """Stratified pool: per class, an equal share from every (county, year) source where possible."""
    df = pd.concat(frames, ignore_index=True)
    parts = []
    for cls in PATTERNS:
        sub = df[df["label"] == cls]
        groups = list(sub.groupby(["code", "year"]))
        if not groups:
            continue
        quota = max(per_class // len(groups), 1)
        take = [g.sample(min(len(g), quota), random_state=seed) for _, g in groups]
        got = pd.concat(take)
        rest = sub.drop(got.index)
        if len(got) < per_class and len(rest):
            got = pd.concat([got, rest.sample(min(len(rest), per_class - len(got)), random_state=seed)])
        parts.append(got)
    return pd.concat(parts, ignore_index=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", type=int, default=2026)
    ap.add_argument("--skip-training", action="store_true")
    ap.add_argument("--skip-validation", action="store_true")
    ap.add_argument("--only", default=None)
    args = ap.parse_args()
    s, p = Settings.load(), Params()
    codes = [args.only] if args.only else list(TRAINING_YEARS)
    t0 = time.time()

    frames = {}
    for code in TRAINING_YEARS:
        path = demo_dir(code) / "training_samples.parquet"
        if args.skip_training and path.exists():
            frames[code] = pd.read_parquet(path)
            continue
        print(f"== training samples {code} {TRAINING_YEARS[code]}", flush=True)
        county = get_county(code, s)
        tr = build_training(county, p, s, RunLog(say), years=TRAINING_YEARS[code])
        path.parent.mkdir(parents=True, exist_ok=True)
        tr[TRAIN_COLS].to_parquet(path, index=False)
        frames[code] = tr[TRAIN_COLS]
    pool = pooled(list(frames.values()), POOL_PER_CLASS, p.seed)
    pool.to_parquet(POOL_PATH, index=False)
    print(f"== pool: {len(pool)} parcels", pool.groupby(["label"]).size().to_dict(), flush=True)

    if not args.skip_validation:
        plain = ["130182", "130183", "130181"]
        train19 = pd.concat([frames[c][frames[c]["year"] == 2019] for c in plain], ignore_index=True)
        for code in plain:
            print(f"== validation: 2019 maps of the three plain counties -> {code} 2020", flush=True)
            cross_year(code, 2019, 2020, p, s, RunLog(say), train=train19, train_from="Gaocheng, Jinzhou and Xinji")

    for code in codes:
        print(f"== run {code} {args.target}", flush=True)
        res = run_analysis(code, args.target, p, s, on_event=say, out_root=DEMO_DIR, train=pool)
        county = get_county(code, s)
        grid = make_grid(county.geometry, p.resolution)
        comp = Composites.load(s.cache_dir / f"s2_{code}_{args.target}_{grid.res:.0f}m.npz")
        ndvi_rgb_png(comp, geometry_mask(county.geometry, grid), res.run_dir / "ndvi_rgb.png")
        print(res.crops.to_string(index=False), flush=True)

    export_demo_boundaries(list(TRAINING_YEARS), s)
    print(f"== demo built in {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
