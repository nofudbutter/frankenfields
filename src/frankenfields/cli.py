"""Command line: list counties, inspect inputs, run an analysis, validate across years."""

from __future__ import annotations

import argparse
import json
import sys

from .config import Params, Settings


def _print_event(e) -> None:
    mark = {"info": " ", "ok": "+", "warn": "!", "error": "x"}[e.status]
    print(f"[{mark}] {e.step:9s} {e.message}", flush=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="frankenfields", description="Planting-structure reports for Hebei counties.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("counties", help="list counties")
    c.add_argument("--zone", default=None)
    i = sub.add_parser("inspect", help="inventory of all inputs for a county")
    i.add_argument("--county", required=True)
    r = sub.add_parser("run", help="run the analysis for a county and season")
    r.add_argument("--county", required=True)
    r.add_argument("--year", type=int, default=2026)
    r.add_argument("--threshold", type=float, default=Params.threshold)
    r.add_argument("--model", choices=["tabpfn", "hgb"], default="tabpfn")
    r.add_argument("--rebuild-training", action="store_true")
    r.add_argument("--out", default=None, help="output root (default: runs/)")
    v = sub.add_parser("validate", help="train on one season, test on the next")
    v.add_argument("--county", required=True)
    v.add_argument("--train-year", type=int, default=2019)
    v.add_argument("--test-year", type=int, default=2020)
    args = ap.parse_args(argv)
    settings = Settings.load()

    if args.cmd == "counties":
        from .regions import load_counties

        g = load_counties(settings)
        if args.zone:
            g = g[g["zone"] == args.zone]
        print(g[["code", "name_en", "city_en", "zone_name", "area_km2"]].round(1).to_string(index=False))
    elif args.cmd == "inspect":
        from .inputs import inspect_inputs
        from .regions import get_county
        from .runlog import RunLog

        inspect_inputs(settings, get_county(args.county, settings), log=RunLog(_print_event))
    elif args.cmd == "run":
        from pathlib import Path

        from .pipeline import run_analysis

        res = run_analysis(args.county, args.year, Params(threshold=args.threshold), settings, on_event=_print_event,
                           out_root=Path(args.out) if args.out else None, prefer=args.model, rebuild_training=args.rebuild_training)
        print()
        print(res.crops.to_string(index=False))
        print()
        print(res.patterns.to_string(index=False))
    elif args.cmd == "validate":
        from .runlog import RunLog
        from .validate import cross_year

        out = cross_year(args.county, args.train_year, args.test_year, settings=settings, log=RunLog(_print_event))
        print(json.dumps({k: out[k] for k in ("overall_accuracy", "macro_f1", "kappa", "per_class_f1", "area")}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
