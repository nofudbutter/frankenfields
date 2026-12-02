"""MCP server: lets an AI assistant (for example Kiro) run the planting-structure agent from chat.

Start: `python -m frankenfields.mcp_server` (stdio transport). Configured in `.kiro/settings/mcp.json`.
"""

from __future__ import annotations

import json

try:  # MCP Python SDK 2.x
    from mcp.server.mcpserver import MCPServer as _Server
except ImportError:  # 1.x
    from mcp.server.fastmcp import FastMCP as _Server

from .config import DEMO_COUNTIES, DEMO_DIR, Params, Settings
from . import store

mcp = _Server("frankenfields", instructions="Planting-structure reports (winter wheat, maize) for Hebei counties from Sentinel-2 imagery.")


@mcp.tool()
def list_counties(zone: str | None = None, with_results_only: bool = False) -> list[dict]:
    """List Hebei counties (2009 administrative codes) with English names, city, zone and area.

    zone: one of central_south, southeast, east, north (optional).
    with_results_only: only counties that already have a finished analysis.
    """
    from .regions import load_counties

    g = load_counties(Settings.load())
    if zone:
        g = g[g["zone"] == zone]
    runs = store.available_runs()
    done = runs.groupby("code")["season"].apply(lambda s: sorted(int(x) for x in s)).to_dict() if not runs.empty else {}
    out = [{"code": r.code, "name": r.name_en, "city": r.city_en, "zone": r.zone_name, "area_km2": round(float(r.area_km2), 1),
            "seasons_with_results": done.get(r.code, []), "demo": r.code in DEMO_COUNTIES} for r in g.itertuples()]
    return [o for o in out if o["seasons_with_results"]] if with_results_only else out


@mcp.tool()
def inspect_inputs(county_code: str) -> list[dict]:
    """Inventory of every input for a county: location, format, CRS, resolution, coverage and problems."""
    from dataclasses import asdict

    from .inputs import inspect_inputs as _inspect
    from .regions import get_county

    s = Settings.load()
    return [asdict(r) for r in _inspect(s, get_county(county_code, s))]


@mcp.tool()
def run_analysis(county_code: str, season: int = 2026, confidence_threshold: float = 0.6, use_saved: bool = True) -> dict:
    """Planting-structure analysis for one county and season (harvest year).

    Returns sown area per crop (winter wheat, summer maize, single-season maize, other crops),
    land area per cropping pattern, the model used and the run directory. With use_saved=True a
    finished run is reused (and re-thresholded instantly); a fresh run streams Sentinel-2 imagery
    and takes several minutes per county.
    """
    if use_saved:
        run = store.load(county_code, season, confidence_threshold)
        if run is not None:
            return {"reused_saved_run": True, **store.summary(run)}
    from .pipeline import run_analysis as _run

    run = _run(county_code, season, Params(threshold=confidence_threshold), Settings.load())
    return {"reused_saved_run": False, **store.summary(run), "log_tail": [e["message"] for e in run.log[-8:]]}


@mcp.tool()
def get_report(county_code: str, season: int = 2026, confidence_threshold: float = 0.6, fmt: str = "markdown") -> str:
    """The crop table and pattern table of a finished run, as markdown (default) or CSV text."""
    run = store.load(county_code, season, confidence_threshold)
    if run is None:
        return f"No finished run for county {county_code}, season {season}. Call run_analysis first."
    if fmt == "csv":
        return "# crop_report.csv\n" + run.crops.to_csv(index=False) + "\n# pattern_report.csv\n" + run.patterns.to_csv(index=False)
    head = f"## {run.county['name']} ({run.county['city']}), season {run.year}\nModel: {run.meta.get('model')}\n\n"
    return head + "### Sown area per crop\n" + store.table_markdown(run.crops) + "\n\n### Land area per cropping pattern\n" + store.table_markdown(run.patterns)


@mcp.tool()
def explain_parcel(county_code: str, parcel_id: int, season: int = 2026, confidence_threshold: float = 0.6) -> dict:
    """Why a parcel got its label: class probabilities, confidence, area and its monthly NDVI curve."""
    run = store.load(county_code, season, confidence_threshold)
    if run is None:
        return {"error": f"no finished run for {county_code} {season}"}
    return store.explain(run, parcel_id)


@mcp.tool()
def run_log(county_code: str, season: int = 2026, only_warnings: bool = False) -> list[dict]:
    """The agent's step-by-step log of a finished run (inputs found, scenes used, problems, decisions)."""
    run = store.load(county_code, season)
    if run is None:
        return [{"error": f"no finished run for {county_code} {season}"}]
    events = run.log
    if only_warnings:
        events = [e for e in events if e["status"] in ("warn", "error")]
    return [{"step": e["step"], "status": e["status"], "message": e["message"]} for e in events]


@mcp.tool()
def validation_results(county_code: str) -> list[dict]:
    """Cross-year validation results (train on one season's maps, predict the next) for a county."""
    out = []
    for p in sorted((DEMO_DIR / str(county_code)).glob("validation_*.json")):
        d = json.loads(p.read_text())
        out.append({k: d[k] for k in ("train_year", "test_year", "model", "overall_accuracy", "kappa", "macro_f1",
                                      "per_class_f1", "reference_parcels", "area", "caveat")})
    return out or [{"error": f"no validation results for {county_code}"}]


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
