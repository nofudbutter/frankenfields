# Implementation Plan

- [x] 1. Project scaffold and guard rails
  - Create package layout, `pyproject.toml`, MIT license, `.gitignore` (raw data, caches), README
    skeleton, steering files and hooks (English-only check, fast tests).
  - _Requirements: 7.1, 7.2_

- [x] 2. Configuration, run log and regions
  - [x] 2.1 `config.py` with class lists, defaults and local data paths (`local_data.toml` / env).
  - [x] 2.2 `runlog.py` structured events.
  - [x] 2.3 `regions.py`: find county layers by schema, English names, zone and city from codes.
  - _Requirements: 1.1, 6.2, 7.2_

- [x] 3. Input inspection
  - [x] 3.1 Inventory for shapefiles, GeoTIFFs (plain and inside .zip), archives, STAC, WorldCover.
  - [x] 3.2 Clear errors for missing sidecars, unsupported formats, missing coverage.
  - [x] 3.3 CRS comparison that catches Albers parameter differences.
  - _Requirements: 1.1, 1.2, 1.3_

- [x] 4. Imagery
  - [x] 4.1 Grid builder (UTM zone of centroid, 10 m) and warp helpers.
  - [x] 4.2 STAC search, duplicate reduction, per-month date selection.
  - [x] 4.3 Threaded COG reads with scale/offset and SCL masking; monthly NDVI/NDMI composites.
  - [x] 4.4 Coverage check and cache.
  - _Requirements: 1.4, 1.5_

- [x] 5. Parcels
  - [x] 5.1 WorldCover cropland mask.
  - [x] 5.2 Felzenszwalb segmentation, county clip, minimum size, relabel.
  - [x] 5.3 `bincount` zonal statistics and per-parcel features.
  - [x] 5.4 Polygons, simplification, equal-area hectares.
  - _Requirements: 2.1, 2.2, 2.3_

- [x] 6. Weak labels and classifier
  - [x] 6.1 Historical map fractions per parcel (wheat zip, maize per-province files).
  - [x] 6.2 Purity and crop-calendar rules, per-class caps, training sample export.
  - [x] 6.3 `CropModel` with TabPFN, fallback and confidence threshold.
  - _Requirements: 3.1, 3.2, 3.3, 3.4_

- [x] 7. Report
  - [x] 7.1 Pattern and crop tables, CSV writer.
  - [x] 7.2 Property-based tests for shares, sums, CSV round trip, threshold monotonicity.
  - _Requirements: 4.1, 4.2, 4.3, 4.4_

- [x] 8. Pipeline, CLI and cross-year validation
  - [x] 8.1 `run_analysis` with artifacts (`parcels.parquet`, CSVs, `run_log.json`, `meta.json`).
  - [x] 8.2 CLI.
  - [x] 8.3 Train 2019 -> predict 2020 validation with confusion matrix and area differences.
  - [x] 8.4 Demo runs: three plain counties and one northern county, seasons 2026 and 2020.
  - _Requirements: 5.1, 5.2, 6.3_

- [x] 9. Agent interface
  - [x] 9.1 MCP server with five tools; `.kiro/settings/mcp.json`.
  - [x] 9.2 Streamlit app: map, report and CSV download, parcel inspector, agent log, validation, data tabs.
  - _Requirements: 2.4, 4.3, 6.1, 6.2_

- [ ] 10. Ship
  - [x] 10.1 README with setup, data sources, licenses and disclosure.
  - [ ] 10.2 Hosted app.
  - [x] 10.3 Demo video script, write-up on how Kiro was used.
  - [ ] 10.4 Final data/license check, then make the GitHub repo public.
  - _Requirements: 7.1, 7.3, 7.4_
