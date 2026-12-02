# Design Document

## Overview

FrankenFields turns a county name and a season into a parcel map and two CSV reports. The
pipeline runs locally or on a small CPU host. It needs no accounts: imagery and the cropland
mask stream from public AWS buckets, and the historical crop maps are only needed once, to build
training samples.

```
county + season
   │
   ▼
[1 inspect] boundaries · crop maps · STAC scenes · WorldCover      → inventory + problems
   │
   ▼
[2 imagery] monthly Sentinel-2 composites Mar–Sep (NDVI, NDMI)      → 14-band stack, 10 m UTM grid
   │
   ▼
[3 parcels] Felzenszwalb segmentation → parcels ≥ 0.3 ha            → parcel raster + polygons
   │          WorldCover cropland fraction per parcel
   ▼
[4 features] per-parcel monthly means + phenology metrics           → feature table
   │
   ▼
[5 labels]  (training years only) wheat/maize map fractions per parcel
   │          purity rules + crop-calendar rules                       → training samples
   ▼
[6 classify] TabPFN (fallback: HistGradientBoosting) + threshold     → pattern + confidence
   │
   ▼
[7 report]  crop table (sown area) + pattern table (land area)       → CSV + app + MCP
```

Every step appends events to a run log (`RunLog`), which is what the app shows as the agent's
reasoning trail and what the MCP tools return.

## Key decisions

| Decision | Choice | Why |
|---|---|---|
| Imagery source | Earth Search STAC (`sentinel-2-l2a`, AWS Open Data) | No account, works for judges and on a hosted app; GEE needs per-user projects and quotas |
| Unit of analysis | Parcels from segmentation | Strip fields in the plain are 1-5 pixels wide; parcels give stable area statistics and cut classification work from ~10 M pixels to ~20 k rows per county |
| Classes | `wheat_maize`, `maize_single`, `wheat_single`, `other_crop`, `unclassified` | ~70% of Hebei wheat is double-cropped with summer maize; a wheat-or-maize label is wrong for most of the plain |
| Labels | Historical 30 m maps (2019, 2020) + purity + crop-calendar rules | No field samples exist; this is the "historical products as teachers" approach (CROPUP, Lei et al. 2024) |
| Classifier | TabPFN v2 (2.2.1), fallback HistGradientBoosting | Strong on small tabular training sets, native NaN support, no tuning |
| Report convention | Sown area per crop (double-cropped land counts for both crops) + land area per pattern | Matches statistical-yearbook sown-area statistics |
| Area computation | Polygon areas in Albers equal-area (CM 105°E, 25°/47°) | Consistent hectares; UTM is conformal, not equal-area |

## Architecture and components

Package `src/frankenfields/`:

| Module | Responsibility | Main interface |
|---|---|---|
| `config.py` | Paths, constants, class list, local data config (`local_data.toml` or env vars) | `Settings`, `PATTERNS`, `CROPS` |
| `runlog.py` | Structured event log | `RunLog.event(step, status, message, **details)` |
| `regions.py` | Read county layers, English names (pinyin), zones/cities from codes | `load_counties() -> GeoDataFrame`, `get_county(code)` |
| `inputs.py` | Inventory and validation of every input | `inspect_inputs(county, year) -> Inventory` |
| `grid.py` | Target grid (UTM zone of centroid, 10 m, snapped) and reprojection helpers | `make_grid(geom) -> Grid`, `warp_to_grid(src, grid)` |
| `imagery.py` | STAC search, scene selection, COG reads, SCL mask, scale/offset, monthly composites | `build_composites(grid, year, log) -> Composites` |
| `worldcover.py` | WorldCover tiles for a grid, cropland mask | `cropland_mask(grid) -> ndarray[bool]` |
| `parcels.py` | Segmentation, filtering, zonal statistics, polygonization | `segment(composites, county_mask) -> labels`, `polygons(labels, grid)` |
| `features.py` | Per-parcel features | `parcel_features(labels, composites) -> DataFrame` |
| `labels.py` | Historical map fractions, purity and calendar rules | `weak_labels(labels, grid, year, features) -> Series` |
| `classify.py` | Model wrapper with threshold | `CropModel.fit(X, y)`, `.predict(X, threshold)` |
| `report.py` | Crop and pattern tables, CSV writer | `pattern_table(df)`, `crop_table(df)`, `write_csv(...)` |
| `pipeline.py` | Orchestration, caching, run artifacts | `run_analysis(county_code, year, ...) -> RunResult` |
| `validate.py` | Cross-year validation | `cross_year(county_code, train_year, test_year)` |
| `mcp_server.py` | MCP tools over the pipeline | `list_counties`, `inspect_inputs`, `run_analysis`, `get_report`, `explain_parcel` |
| `cli.py` | Command line entry point | `frankenfields run --county 130182 --year 2026` |

`app/streamlit_app.py` is the web UI: county picker, map (pydeck), report tables with CSV
download, parcel inspector (monthly NDVI curve + class probabilities), agent log, validation and
data-inventory tabs.

## Data processing details

### Grid
- CRS: UTM zone of the county centroid (`EPSG:326xx`), 10 m pixels, bounds snapped to 10 m.
- All rasters are warped onto this grid with explicit source CRS (nearest for categorical data,
  bilinear for reflectance). This is where the Albers 25°/47° vs 25°/48° difference is handled.

### Imagery (Requirement 1.4, 1.5)
- STAC query: collection `sentinel-2-l2a`, county bbox, months March to September of the
  season year, `eo:cloud_cover <= 60`.
- Duplicate items (same MGRS tile and date, different processing versions) are reduced to the
  newest processing baseline.
- Per month: rank acquisition dates by mean cloud cover and keep up to 3 dates; a date uses all
  tiles intersecting the county.
- Assets: `red` (B04), `nir` (B08), `swir16` (B11), `scl`. Reflectance = DN * 1e-4; the
  baseline 04.00+ offset (-0.1) is applied only when the catalog has not harmonized the scene
  (`earthsearch:boa_offset_applied` false). Earth Search's `raster:bands` offset is stale for
  harmonized scenes and is ignored (verified on paired `_0_`/`_1_` items of the same date).
  DN 0 is nodata.
- SCL classes dropped: 0, 1, 3, 8, 9, 10, 11 (no data, saturated, shadow, clouds, cirrus, snow).
- Per scene: NDVI = (nir - red) / (nir + red); NDMI = (nir - swir16) / (nir + swir16).
- Monthly composite = maximum-NDVI observation (NDMI from the same observation). The SCL misses
  haze on some dates, and haze always lowers NDVI. Observation counts are kept for the coverage
  check.
- Reads run in a thread pool (I/O bound, GDAL releases the GIL); results are cached per county
  and year under `cache/`.

### Parcels (Requirement 2)
- Segmentation image: three channels NDVI April, June, August (scaled to 0-1, gaps filled with
  the channel median), Felzenszwalb graph segmentation (`scale=150`, `sigma=0.5`,
  `min_size=50` px). Scale 150 was chosen by comparing 60/150/300/500 on Jinzhou 2020:
  60 splits strip fields into slivers (54k parcels), 300+ merges strips with different crops.
- Pixels outside the county are removed; segments are relabelled 1..N; parcels below 0.3 ha
  are dropped.
- Cropland fraction per parcel from WorldCover class 40 (warped with nearest).
- Zonal statistics use `numpy.bincount` on the label raster (one pass per band).
- Polygons from `rasterio.features.shapes`, simplified by 5 m for display, areas computed in
  Albers equal-area from the polygons.

### Features (Requirement 3)
Per parcel: monthly mean NDVI and NDMI for March to September (14 values), plus
`ndvi_spring_max` (Mar-May), `ndvi_summer_max` (Jul-Sep), `ndvi_may_minus_jun`,
`ndvi_aug_minus_jun`. Missing months stay NaN.

### Weak labels (Requirement 3.3)
- Fractions of wheat and maize pixels per parcel from the training-year maps.
- Pure rules: `wheat_maize` if wheat >= 0.8 and maize >= 0.8; `maize_single` if maize >= 0.8 and
  wheat <= 0.1; `wheat_single` if wheat >= 0.8 and maize <= 0.1; `other_crop` if both <= 0.05 and
  the parcel is cropland. Everything else is not used for training.
- Crop-calendar rules: wheat present requires `ndvi_spring_max >= 0.5`; maize present requires
  `ndvi_summer_max >= 0.5`; `maize_single` requires `ndvi_spring_max < 0.4`; `wheat_single`
  requires `ndvi_summer_max < 0.6` (a green summer means the maize map missed the maize: without
  this rule 2019 -> 2020 agreement in Xinji was 0.43, with it 0.89).
- Model: one 4-class TabPFN on raw + anomaly features (monthly value minus the county-season
  cropland median). Chosen by a year-out test (train on 2019 labels of three counties, test on
  2020): map agreement 0.82-0.89 per county. A per-season two-model variant was tested and
  dropped (worse in two of three counties).
- At most 400 samples per class per year, sampled with a fixed seed.
- Training samples (features, label, year, area) are written to `data/demo/<county>/` so the
  hosted app can run without the original maps (Requirement 6.3).

### Classification (Requirement 3.1, 3.2, 3.4)
- `TabPFNClassifier(n_estimators=4, device="mps" | "cpu")`, prediction in batches of 2,000.
- Fallback `HistGradientBoostingClassifier(max_iter=300, random_state=0)`.
- `pattern = argmax(p)` if `max(p) >= threshold` else `unclassified`; non-cropland parcels get
  `non_cropland` and are excluded from the report.

### Report (Requirement 4)
- Pattern table: land area, share of cropland, parcel count for the four patterns plus
  `unclassified`.
- Crop table: winter wheat = `wheat_maize` + `wheat_single`; summer maize = `wheat_maize`;
  single-season maize = `maize_single`; other crops = `other_crop`. Share = crop sown area /
  total sown area.
- The app renders the same `DataFrame` objects that are written to CSV.

## Data models

`parcels.parquet` (GeoParquet, EPSG:4326): `parcel_id:int`, `area_ha:float`,
`cropland_frac:float`, `is_cropland:bool`, `pattern:str`, `confidence:float`,
`p_<pattern>:float` (x4), feature columns, `geometry`.

`run_log.json`: list of `{"t": iso-time, "step": str, "status": "info|ok|warn|error",
"message": str, "details": {...}}`.

`meta.json`: county, season, parameters, scenes per month, model, timings, package versions.

## Error handling

- Inputs are checked before any heavy work. A missing or unsupported required input raises
  `InputError` with the input name and reason; the run log keeps the event, and the app and MCP
  tools show it.
- Network reads retry 3 times with backoff; a scene that still fails is skipped and logged.
- A month with no usable scene is kept as NaN and logged as low coverage.
- If no training samples can be built for a class, the class is dropped from the model and the
  run log says so.

## Testing strategy

- Unit tests: scale/offset handling, duplicate-scene reduction, SCL masking, grid snapping,
  Albers 25/47 vs 25/48 reprojection, input inspection errors, label rules, report tables.
- Property-based tests (Hypothesis):
  1. For any parcel table, pattern shares and crop shares each sum to 100 within 0.01.
  2. Crop sown areas equal the sums of the matching pattern land areas.
  3. Writing a report to CSV and reading it back gives the same numbers as the in-app table.
  4. Raising the confidence threshold never decreases the number of unclassified parcels.
  5. Zonal means from `bincount` equal a naive per-parcel mean.
- Network tests (marked `network`) run one small STAC query and one COG window read.
- End-to-end: a cached demo county run must reproduce its committed report.
