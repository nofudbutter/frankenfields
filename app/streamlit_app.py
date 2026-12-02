"""FrankenFields web app: planting-structure reports for Hebei counties."""

from __future__ import annotations

import base64
import json
from pathlib import Path

import altair as alt
import numpy as np
import pandas as pd
import pydeck as pdk
import shapely
import streamlit as st

from frankenfields.config import (DEMO_DIR, MONTH_NAMES, MONTHS, NON_CROPLAND, PATTERN_COLORS, PATTERN_LABELS, PATTERNS,
                                  REPORT_PATTERNS, Params, Settings)
from frankenfields import store

st.set_page_config(page_title="FrankenFields", page_icon=":material/grid_view:", layout="wide")

ICONS = {"info": ":material/info:", "ok": ":material/check_circle:", "warn": ":material/warning:", "error": ":material/error:"}
CSS = """
<style>
.block-container {padding-top: 2.2rem; max-width: 1480px;}
h1, h2, h3, h4 {font-weight: 600; letter-spacing: -0.01em; color: #1F2328;}
div[data-testid="stMetric"] {background: #F7F8FA; border: 1px solid #E3E5E8; border-radius: 6px; padding: 12px 16px;}
div[data-testid="stMetricLabel"] p {color: #5A6270; font-size: 0.85rem;}
div[data-testid="stMetricValue"] {font-size: 1.45rem; font-weight: 600; color: #1F2328;}
.ff-sub {color: #5A6270; margin: -0.4rem 0 0.8rem 0;}
.ff-legend {color: #3A404A; font-size: 0.85rem;}
.ff-legend span {display:inline-block; width:11px; height:11px; border-radius:2px; margin:0 6px 0 14px; vertical-align:middle;}
.ff-tag {font-size:0.78rem; padding:2px 9px; border-radius:4px; background:#EEF0F3; color:#3A404A;
         border:1px solid #E3E5E8; margin-right:6px;}
section[data-testid="stSidebar"] {border-right: 1px solid #E3E5E8;}
[data-stale="true"] {opacity: 1 !important; transition: none !important;}
div[data-testid="stStatusWidget"] {visibility: hidden;}
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)


@st.cache_data(show_spinner=False)
def runs_index() -> pd.DataFrame:
    return store.available_runs()


@st.cache_resource(show_spinner=False)
def load_run_cached(code: str, season: int):
    return store.load(code, season)


@st.cache_data(show_spinner=False)
def run_for(code: str, season: int, threshold: float):
    run = store.with_threshold(load_run_cached(code, season), threshold)
    return run.parcels, run.patterns, run.crops, run.log, run.meta, run.county


@st.cache_data(show_spinner=False)
def map_features(code: str, season: int, threshold: float) -> dict:
    parcels = run_for(code, season, threshold)[0]
    crop = parcels[parcels["pattern"] != NON_CROPLAND][["parcel_id", "pattern", "confidence", "area_ha", "geometry"]].copy()
    crop["label"] = crop["pattern"].map(PATTERN_LABELS)
    crop["conf_pct"] = (100 * crop["confidence"]).round(0)
    crop["area"] = crop["area_ha"].round(2)
    crop["color"] = [list(PATTERN_COLORS[p]) + [200] for p in crop["pattern"]]
    crop["geometry"] = shapely.set_precision(crop.geometry.values, 1e-5)  # ~1 m, smaller payload
    return json.loads(crop.drop(columns=["confidence", "area_ha", "pattern"]).to_json(drop_id=True))


def overlay_layer(code: str, season: int):
    png = DEMO_DIR / str(code) / str(season) / "ndvi_rgb.png"
    meta = png.with_suffix(".json")
    if not png.exists() or not meta.exists():
        return None
    b = json.loads(meta.read_text())["bounds"]
    uri = "data:image/png;base64," + base64.b64encode(png.read_bytes()).decode()
    return pdk.Layer("BitmapLayer", id="ndvi", image=pdk.types.String(uri), bounds=[[b[0], b[1]], [b[0], b[3]], [b[2], b[3]], [b[2], b[1]]], opacity=0.9)


def boundary_layer(code: str):
    path = DEMO_DIR / "hebei_demo_counties.geojson"
    if not path.exists():
        return None
    gj = json.loads(path.read_text())
    gj["features"] = [f for f in gj["features"] if str(f["properties"]["code"]) == str(code)]
    return pdk.Layer("GeoJsonLayer", id="county", data=gj, stroked=True, filled=False, get_line_color=[60, 64, 72, 230],
                     line_width_min_pixels=2)


def legend_html() -> str:
    items = "".join(f'<span style="background:rgb{PATTERN_COLORS[p]}"></span>{PATTERN_LABELS[p]}' for p in REPORT_PATTERNS)
    return f'<div class="ff-legend">{items}</div>'


def ndvi_chart(info: dict) -> alt.Chart:
    order = [MONTH_NAMES[m] for m in MONTHS]
    curve = pd.DataFrame({"month": list(info["monthly_ndvi"].keys()), "NDVI": list(info["monthly_ndvi"].values())})
    x = alt.X("month:O", scale=alt.Scale(domain=order), sort=order, title=None, axis=alt.Axis(labelAngle=0))
    seasons = pd.DataFrame([{"month": "Mar", "end": "Jun", "label": "wheat"}, {"month": "Jul", "end": "Sep", "label": "maize"}])
    band = alt.Chart(seasons).mark_rect(opacity=0.35, color="#E9EBEF").encode(x=x, x2="end:O")
    line = alt.Chart(curve).mark_line(point=True, color="#3B5B7A", strokeWidth=2.5).encode(
        x=x, y=alt.Y("NDVI:Q", scale=alt.Scale(domain=[-0.1, 1.0])), tooltip=["month", alt.Tooltip("NDVI:Q", format=".2f")])
    return (band + line).properties(height=230, title="Monthly NDVI")


def prob_chart(info: dict) -> alt.Chart:
    df = pd.DataFrame({"pattern": [PATTERN_LABELS[p] for p in info["probabilities"]],
                       "probability": [v or 0.0 for v in info["probabilities"].values()],
                       "color": ["rgb" + str(PATTERN_COLORS[p]) for p in info["probabilities"]]})
    return alt.Chart(df).mark_bar().encode(
        x=alt.X("probability:Q", scale=alt.Scale(domain=[0, 1])), y=alt.Y("pattern:N", sort=None, title=None, axis=alt.Axis(labelLimit=220)),
        color=alt.Color("color:N", scale=None), tooltip=["pattern", alt.Tooltip("probability:Q", format=".2f")]
    ).properties(height=170, title="Class probabilities (TabPFN)")


# ---------------------------------------------------------------- sidebar
runs = runs_index()
st.sidebar.title("FrankenFields")
st.sidebar.caption("Planting-structure reports for Hebei counties from Sentinel-2 imagery, "
                   "historical crop maps and a tabular foundation model.")
if runs.empty:
    st.error("No analysis results found. Run `frankenfields run --county 130182 --year 2026` first.")
    st.stop()
counties = runs.drop_duplicates("code").sort_values("county")
labels = {r.code: r.county for r in counties.itertuples()}
code = st.sidebar.selectbox("County", list(labels), format_func=lambda c: f"{labels[c]} ({c})")
seasons = sorted(runs[runs.code == code].season.unique(), reverse=True)
season = st.sidebar.selectbox("Season (harvest year)", seasons, help="Winter wheat is sown in October of the previous year.")
threshold = st.sidebar.slider("Confidence threshold", 0.40, 0.95, 0.60, 0.05,
                              help="Parcels whose best class probability is below this are reported as unclassified.")
show_ndvi = st.sidebar.toggle("Show Sentinel-2 NDVI (Apr / Jun / Aug as RGB)", value=False)

with st.sidebar.expander("Run a live analysis", icon=":material/satellite_alt:"):
    st.caption("Streams Sentinel-2 from the public Earth Search catalog, segments parcels and classifies them. "
               "Takes a few minutes per county.")
    from frankenfields.regions import load_counties

    try:
        all_c = load_counties(Settings.load())
    except FileNotFoundError:
        all_c = None
    if all_c is not None and len(all_c):
        opts = {r.code: f"{r.name_en} ({r.city_en})" for r in all_c.sort_values("name_en").itertuples()}
        live_code = st.selectbox("County to analyse", list(opts), format_func=lambda c: opts[c], key="live_code",
                                 index=list(opts).index(code) if code in opts else 0)
        live_year = st.number_input("Season", min_value=2019, max_value=2026, value=2026, step=1, key="live_year")
        fast = st.toggle("Fast model (gradient boosting instead of TabPFN)", value=False)
        if st.button("Run analysis", type="primary", use_container_width=True):
            from frankenfields.pipeline import run_analysis

            with st.status("Agent at work...", expanded=True) as status:
                def show(e):
                    status.write(f"{ICONS[e.status]} **{e.step}** {e.message}")
                try:
                    run_analysis(live_code, int(live_year), Params(threshold=float(threshold)), Settings.load(), on_event=show,
                                 prefer="hgb" if fast else "tabpfn", inspect=False)
                    status.update(label="Analysis finished", state="complete")
                    runs_index.clear()
                    load_run_cached.clear()
                    run_for.clear()
                    map_features.clear()
                except Exception as exc:  # noqa: BLE001 - show the reason instead of failing silently
                    status.update(label=f"Analysis failed: {exc}", state="error")
            st.info("Select the county and season above to view the new run.")

parcels, patterns, crops, log, meta, county = run_for(code, int(season), float(threshold))

# ---------------------------------------------------------------- header
st.markdown(f"## {county['name']}")
st.markdown(f'<div class="ff-sub">{county["city"]} prefecture, Hebei · {season} season planting-structure report</div>',
            unsafe_allow_html=True)
st.markdown(f'<span class="ff-tag">{county["zone"]}</span><span class="ff-tag">{meta.get("model", "")}</span>'
            f'<span class="ff-tag">{len(parcels):,} parcels</span><span class="ff-tag">Sentinel-2 L2A, 10 m</span>',
            unsafe_allow_html=True)
c = crops.set_index("crop")
pt = patterns.set_index("pattern")
k = st.columns(5)
k[0].metric("Winter wheat", f"{c.loc['winter_wheat', 'sown_area_ha']:,.0f} ha")
k[1].metric("Summer maize (after wheat)", f"{c.loc['summer_maize', 'sown_area_ha']:,.0f} ha")
k[2].metric("Single-season maize", f"{c.loc['single_season_maize', 'sown_area_ha']:,.0f} ha")
k[3].metric("Double-cropped cropland", f"{pt.loc['wheat_maize', 'share_of_cropland_pct']:.1f} %")
k[4].metric("Unclassified", f"{pt.loc['unclassified', 'share_of_cropland_pct']:.1f} %",
            help="Share of cropland the agent refused to label at this confidence threshold.")

tab_map, tab_report, tab_log, tab_val, tab_data = st.tabs(["Map", "Report", "Agent log", "Validation", "Data"])

# ---------------------------------------------------------------- map
with tab_map:
    left, right = st.columns([2.2, 1])
    with left:
        feats = map_features(code, int(season), float(threshold))
        layers = []
        if show_ndvi and (ov := overlay_layer(code, int(season))):
            layers.append(ov)
        layers.append(pdk.Layer("GeoJsonLayer", id="parcels", data=feats, pickable=True, stroked=False, filled=True,
                                get_fill_color="properties.color", opacity=0.35 if show_ndvi else 0.85,
                                auto_highlight=True, highlight_color=[31, 35, 40, 120]))
        if bl := boundary_layer(code):
            layers.append(bl)
        cx, cy = parcels.geometry.union_all().centroid.coords[0] if len(parcels) < 2000 else (
            float(parcels.geometry.centroid.x.median()), float(parcels.geometry.centroid.y.median()))
        deck = pdk.Deck(layers=layers, map_style="light_no_labels", initial_view_state=pdk.ViewState(longitude=cx, latitude=cy, zoom=10.6),
                        tooltip={"html": "<b>Parcel {parcel_id}</b><br/>{label}<br/>confidence {conf_pct}%<br/>{area} ha"})
        event = st.pydeck_chart(deck, height=620, on_select="rerun", selection_mode="single-object", key=f"map_{code}_{season}")
        st.markdown(legend_html(), unsafe_allow_html=True)
    with right:
        picked = None
        try:
            objs = event.selection["objects"].get("parcels", [])
            if objs:
                picked = int(objs[0]["properties"]["parcel_id"] if "properties" in objs[0] else objs[0]["parcel_id"])
        except Exception:  # noqa: BLE001
            picked = None
        crop_ids = parcels.loc[parcels["pattern"] != NON_CROPLAND, "parcel_id"]
        default_id = picked or int(parcels.loc[parcels["pattern"] == "wheat_maize", "parcel_id"].iloc[0]
                                   if (parcels["pattern"] == "wheat_maize").any() else crop_ids.iloc[0])
        st.markdown("#### Parcel inspector")
        st.caption("Click a parcel on the map, or type its ID.")
        pid = st.number_input("Parcel ID", min_value=1, max_value=int(parcels["parcel_id"].max()), value=default_id, step=1)
        try:
            info = store.explain(store.RunResult(county, int(season), Path(), parcels, patterns, crops, log, meta), int(pid))
            st.markdown(f"**{info['pattern_label']}**  ·  {info['area_ha']:.2f} ha  ·  "
                        + (f"confidence {100 * info['confidence']:.0f}%" if info["confidence"] is not None else "not cropland"))
            st.altair_chart(ndvi_chart(info), use_container_width=True)
            st.caption("Shaded: winter wheat season (Mar-Jun) and maize season (Jul-Sep).")
            if info["confidence"] is not None:
                st.altair_chart(prob_chart(info), use_container_width=True)
            st.caption(f"Centroid {info['centroid_lon_lat'][1]:.5f} N, {info['centroid_lon_lat'][0]:.5f} E · "
                       f"WorldCover cropland {100 * info['cropland_fraction']:.0f}%")
        except KeyError as exc:
            st.warning(str(exc))

# ---------------------------------------------------------------- report
with tab_report:
    st.markdown("#### Sown area per crop")
    st.caption("Double-cropped parcels count for both winter wheat and summer maize, as in official sown-area statistics.")
    st.dataframe(crops, hide_index=True, use_container_width=True,
                 column_config={"sown_area_ha": st.column_config.NumberColumn("sown area (ha)", format="%.1f"),
                                "share_of_sown_area_pct": st.column_config.NumberColumn("share of sown area (%)", format="%.2f")})
    st.markdown("#### Land area per cropping pattern")
    st.dataframe(patterns, hide_index=True, use_container_width=True,
                 column_config={"area_ha": st.column_config.NumberColumn("area (ha)", format="%.1f"),
                                "share_of_cropland_pct": st.column_config.NumberColumn("share of cropland (%)", format="%.2f")})
    name = county["name"].replace(" ", "_")
    d1, d2, _ = st.columns([1, 1, 2])
    d1.download_button("Download crop_report.csv", crops.to_csv(index=False, float_format="%.2f"),
                       f"{name}_{season}_crop_report.csv", "text/csv", type="primary")
    d2.download_button("Download pattern_report.csv", patterns.to_csv(index=False, float_format="%.2f"),
                       f"{name}_{season}_pattern_report.csv", "text/csv")
    body = patterns[patterns.pattern != "total"].copy()
    body["color"] = ["rgb" + str(PATTERN_COLORS[p]) for p in body.pattern]
    st.altair_chart(alt.Chart(body).mark_bar().encode(
        x=alt.X("area_ha:Q", title="hectares"), y=alt.Y("label:N", sort=None, title=None), color=alt.Color("color:N", scale=None),
        tooltip=["label", alt.Tooltip("area_ha:Q", format=",.0f"), "parcel_count"]).properties(height=200), use_container_width=True)

# ---------------------------------------------------------------- log
with tab_log:
    only_issues = st.toggle("Only warnings and errors", value=False)
    for e in log:
        if only_issues and e["status"] not in ("warn", "error"):
            continue
        st.markdown(f"{ICONS[e['status']]} **{e['step']}** · {e['message']}")

# ---------------------------------------------------------------- validation
with tab_val:
    vals = sorted((DEMO_DIR / str(code)).glob("validation_*.json"))
    if not vals:
        st.info("No cross-year validation for this county yet.")
    for p in vals:
        v = json.loads(p.read_text())
        st.markdown(f"#### Trained on {v['train_year']} maps, predicted {v['test_year']}")
        m = st.columns(4)
        m[0].metric("Overall accuracy", f"{100 * v['overall_accuracy']:.1f} %")
        m[1].metric("Kappa", f"{v['kappa']:.3f}")
        m[2].metric("Macro F1", f"{v['macro_f1']:.3f}")
        m[3].metric("Reference parcels", f"{v['reference_parcels']:,}")
        cm = v["confusion_matrix"]
        cmd = pd.DataFrame(cm["rows_reference_cols_predicted"], index=cm["labels"], columns=cm["labels"])
        long = cmd.reset_index(names="reference").melt(id_vars="reference", var_name="predicted", value_name="parcels")
        heat = alt.Chart(long).mark_rect().encode(x=alt.X("predicted:N", sort=cm["labels"]), y=alt.Y("reference:N", sort=cm["labels"]),
                                                  color=alt.Color("parcels:Q", scale=alt.Scale(scheme="blues")), tooltip=["reference", "predicted", "parcels"])
        text = alt.Chart(long).mark_text(color="#1F2328").encode(x=alt.X("predicted:N", sort=cm["labels"]), y=alt.Y("reference:N", sort=cm["labels"]), text="parcels:Q")
        a, b = st.columns([1.2, 1])
        a.altair_chart((heat + text).properties(height=260, title="Confusion matrix (parcels)"), use_container_width=True)
        b.markdown("Per-class F1")
        b.dataframe(pd.DataFrame({"F1": v["per_class_f1"], "reference parcels": v["per_class_support"]}), use_container_width=True)
        st.markdown("Area against the maps")
        st.dataframe(pd.DataFrame(v["area"]), hide_index=True, use_container_width=True)
        st.caption(v["caveat"])

# ---------------------------------------------------------------- data
with tab_data:
    st.markdown("#### Inputs found for this run")
    inv = [e["details"].get("record", {}) for e in log if e["step"] == "inspect"]
    if inv:
        df = pd.DataFrame(inv)[["role", "name", "format", "crs", "resolution", "status", "message"]]
        st.dataframe(df, hide_index=True, use_container_width=True)
    st.markdown("#### Imagery used")
    rows = [{"month": MONTH_NAMES[int(m)], "dates": ", ".join(d["date"] for d in ds), "tiles": ", ".join(sorted({t for d in ds for t in d["tiles"]})),
             "mean cloud %": round(float(np.mean([d["cloud"] for d in ds])), 1) if ds else None}
            for m, ds in meta.get("scenes", {}).items()]
    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
    st.markdown("#### Training data")
    tr = meta.get("training", {})
    st.write(f"{tr.get('size', 0):,} weak-labelled parcels from the {', '.join(map(str, tr.get('years', [])))} crop maps: "
             + ", ".join(f"{PATTERN_LABELS.get(k, k)} {v}" for k, v in tr.get("counts", {}).items()))
    stats_path = DEMO_DIR / "hebei_county_map_stats_2020.csv"
    if stats_path.exists():
        st.markdown("#### Why cropping patterns: Hebei in the 2020 crop maps")
        z = pd.read_csv(stats_path, dtype={"code": str}).groupby("zone_name")[["wheat_ha", "maize_ha", "wheat_and_maize_ha"]].sum()
        z["maize after wheat (%)"] = (100 * z["wheat_and_maize_ha"] / z["maize_ha"]).round(1)
        tot = z.sum(numeric_only=True)
        st.write(f"Across Hebei the 2020 maps show {tot.wheat_ha / 1e6:.2f} Mha of winter wheat and {tot.maize_ha / 1e6:.2f} Mha "
                 f"of maize; {100 * tot.wheat_and_maize_ha / tot.wheat_ha:.0f}% of the wheat area also carried maize the same year. "
                 "A wheat-or-maize label per field would be wrong for most of the plain.")
        st.dataframe((z / [1000, 1000, 1000, 1]).rename(columns={"wheat_ha": "wheat (kha)", "maize_ha": "maize (kha)",
                     "wheat_and_maize_ha": "wheat and maize (kha)"}).round(1), use_container_width=True)
    st.markdown("#### Sources")
    for k2, v2 in meta.get("sources", {}).items():
        st.markdown(f"- **{k2}**: {v2}")
