# FrankenFields

**An AI agent that writes planting-structure reports for Chinese counties from free satellite
imagery, using old crop maps as teachers.** Built with [Kiro](https://kiro.dev) for Kiroween 2026
(Frankenstein category).

Ask it for a county and a season. It finds the inputs, streams Sentinel-2 imagery, cuts the
county into field parcels, decides for every parcel whether it grew winter wheat, summer maize
after wheat, single-season maize or something else, and returns sown areas, shares and parcel
counts as CSV, with a map behind every number.

- Live app: _(link added at submission)_
- Demo video (2:01): [docs/demo/frankenfields_demo.mp4](docs/demo/frankenfields_demo.mp4) (YouTube link added at submission)
- How Kiro was used: [docs/KIRO.md](docs/KIRO.md)

## Why

National 30 m crop maps of China stop at 2020. Official statistics are annual, late, and come
without maps. In Hebei's North China Plain most fields grow two crops a year (winter wheat from
October to June, then maize until September), so "what is planted here" has two answers per field.
County agriculture bureaus, crop insurers and grain analysts need this season's numbers, per
county, with something they can check.

## What it stitches together

| Part | Era | Projection |
|---|---|---|
| County boundary shapefiles | 2009 (ArcGIS 9.2) | Albers, parallels 25/48 |
| 30 m winter wheat and maize maps of China | 2016-2020 | Albers, parallels 25/47 |
| Sentinel-2 L2A Cloud-Optimized GeoTIFFs on AWS, via STAC | 2019-2026 | UTM 49N/50N |
| ESA WorldCover cropland | 2021 | geographic |
| TabPFN, a transformer pretrained on synthetic tables | 2025 | - |
| MCP server, so Kiro (or any MCP client) is the agent's chat interface | 2026 | - |

The two Albers definitions differ by one standard parallel. Mixing them up silently shifts every
field by 2-3 km, so the agent reads every CRS from the file and says so in its log.

## How it works

1. **Inspect inputs.** Every input is listed with format, CRS, resolution and coverage; missing
   sidecar files, RAR archives and CRS mismatches are reported, not ignored.
2. **Imagery.** Monthly composites (March to September) of NDVI and NDMI at 10 m, built from the
   clearest Sentinel-2 dates. The greenest clear observation per month is kept, because haze
   that the scene classification misses always lowers NDVI.
3. **Parcels.** Felzenszwalb segmentation of the April/June/August NDVI stack splits a county
   into 20,000-35,000 parcels; ESA WorldCover marks which are cropland.
4. **Weak labels.** For 2019 and 2020 the historical maps say which parcels were wheat, maize,
   both or neither. Only pure parcels whose NDVI curve matches the crop calendar are kept.
5. **Classification.** TabPFN assigns each cropland parcel a cropping pattern from its monthly
   curves and their difference from the county's median curve that season (which makes a model
   trained on one year usable in another). A parcel below the confidence threshold is reported as
   unclassified.
6. **Report.** Sown area per crop (double-cropped land counts for both crops, as in official
   statistics) and land area per pattern. The app renders the same tables it writes to CSV.

## Results

![FrankenFields map view](docs/screenshot_map.png)

Year-out test: trained only on the 2019 maps of three plain counties, predicting 2020, compared
with the 2020 maps on pure parcels:

| County | Agreement | Kappa | Wheat area vs map | Maize area vs map |
|---|---|---|---|---|
| Gaocheng | 84.1% | 0.69 | +1% | +30% |
| Jinzhou | 88.3% | 0.79 | -17% | +15% |
| Xinji | 87.7% | 0.57 | -11% | +11% |

The maps are model products, so this measures consistency with them, not field accuracy. Maize
is over-estimated because a green summer after wheat is read as maize; other summer crops
(soybean, vegetables) are the main error source. Details: Validation tab and
`data/demo/*/validation_*.json`.

## Quick start

**One click:** download or clone the repo, then double-click `FrankenFields.command` (macOS),
or run `./run_app.sh` (macOS/Linux) or `run_app.bat` (Windows). The first start installs Python
3.12 and the dependencies with `uv` (a few minutes); after that the app opens in your browser.
**Docker:** `docker build -t frankenfields . && docker run -p 7860:7860 frankenfields`.

**Manual:**

```bash
git clone https://github.com/nofudbutter/frankenfields && cd frankenfields
uv venv .venv --python 3.12
uv pip install --python .venv/bin/python -e ".[tabpfn,dev]"
.venv/bin/streamlit run app/streamlit_app.py      # bundled demo counties, no data download needed
```

Run a fresh analysis (streams about 1-2 GB of imagery per county and season):

```bash
.venv/bin/frankenfields counties --zone central_south
.venv/bin/frankenfields run --county 130182 --year 2026
```

Use it from Kiro: open this folder in Kiro; `.kiro/settings/mcp.json` starts the MCP server.
Then ask, for example, "Which demo counties have results? Give me the 2026 crop report for
Gaocheng and explain parcel 1200."

Building training samples for new counties needs the historical crop maps and boundary
shapefiles locally; copy `local_data.example.toml` to `local_data.toml` and set the paths.

## Tests

```bash
.venv/bin/python -m pytest -m "not network"   # unit + property-based tests (Hypothesis)
python3 scripts/check_english.py               # English-only guard (also enforced by a Kiro hook)
```

## Data, licenses and disclosure

- Code: MIT (see `LICENSE`).
- Data sources and what is bundled: [data/demo/SOURCES.md](data/demo/SOURCES.md). No raw
  third-party dataset is committed; `data/demo/` holds derived per-parcel values and results.
- Pre-existing work: before the hackathon (October 2026) the author reproduced a published
  TabPFN crop-mapping study for another region (Yuxi, Yunnan) using Google Earth Engine. That
  experience shaped the method choices here; no code from it is included. Everything in this
  repository was written during the submission period with Kiro.

## Limitations

- Labels come from historical maps that are model products themselves; agreement with them is
  not field-verified accuracy.
- Parcels are segments of 10 m imagery, so narrow strip fields with different crops can merge.
- v1 covers Hebei and two crops on purpose. Other provinces and crops need their own labels.
