# Requirements Document

## Introduction

FrankenFields is an AI agent that produces a planting-structure report for a county in Hebei
province, China: where winter wheat and maize were grown in a season, how much area each
crop covered, and how many field parcels carried each crop. It stitches together inputs that
were never meant to work together:

- free Sentinel-2 L2A imagery streamed from the public Earth Search STAC catalog (AWS),
- 2009-vintage administrative boundary shapefiles,
- 2019 and 2020 national 30 m winter wheat and maize maps (used only as weak labels),
- ESA WorldCover 2021 (cropland mask),
- the TabPFN tabular foundation model,
- an MCP server so an AI assistant (Kiro) can run the analysis from chat.

Scope of v1 (fixed for the hackathon, no expansion before the one-province flow works):

- Province: Hebei (172 counties in 4 zones). Chosen after a data check: both crop maps cover
  Hebei (2020: 2.26 Mha wheat, 3.43 Mha maize), and the boundary layers are complete.
- Crops: winter wheat and maize. Because about 70% of Hebei's 2020 wheat area was followed by
  summer maize on the same field, a parcel is classified by **cropping pattern**, not by a
  single crop (see Requirement 3).
- Output: CSV reports plus an interactive map. No Google Earth Engine dependency.

Confirmed input formats (data folder check, 2026-12-02):

| Input | Format | CRS / resolution |
|---|---|---|
| County boundaries | ESRI Shapefile (.shp/.shx/.dbf/.prj), UTF-8 names | Albers equal-area, CM 105°E, standard parallels 25°/48°, metres |
| Winter wheat maps 2016-2020 | GeoTIFF uint8 (1 = wheat), inside a .zip | Albers, CM 105°E, standard parallels 25°/47°, 30 m |
| Maize maps 2016-2020 | GeoTIFF uint8 (1 = maize), one file per province (shipped as .rar) | Albers 25°/47°, 30 m |
| Sentinel-2 L2A | Cloud-Optimized GeoTIFF via STAC (red, nir, swir16, scl) | UTM, 10 m / 20 m |
| ESA WorldCover 2021 v200 | Cloud-Optimized GeoTIFF, 3°x3° tiles | EPSG:4326, 10 m |

## Requirements

### Requirement 1: Load and inspect input data

**User Story:** As an agricultural analyst, I want the agent to load imagery, boundaries and
historical crop maps and tell me exactly what it found, so that I can trust the run uses real,
correctly aligned data.

#### Acceptance Criteria

1. WHEN the user starts a run for a county and season THEN the system SHALL report, for every
   input, its path or URL, format, CRS, resolution and whether it covers the county.
2. WHEN an input is missing, incomplete (for example a shapefile without its .shx, .dbf or .prj
   sidecar), unreadable, or in an unsupported format (for example .rar) THEN the system SHALL
   name the input and the reason, and SHALL NOT continue silently.
3. WHEN two inputs declare different coordinate reference systems THEN the system SHALL
   reproject explicitly and log it, including Albers definitions that differ only in a standard
   parallel.
4. WHEN converting Sentinel-2 digital numbers to reflectance THEN the system SHALL apply the
   +1000 offset of processing baseline 04.00+ exactly once, honouring the catalog's
   harmonization flag (`earthsearch:boa_offset_applied`) over per-asset metadata.
5. WHEN a monthly composite has fewer than 2 usable observations for more than half of the
   county THEN the system SHALL mark that month as low coverage in the run log.

### Requirement 2: Extract parcels

**User Story:** As an analyst, I want the agent to split the county into field parcels, so
that crop areas are measured per parcel instead of per noisy pixel.

#### Acceptance Criteria

1. WHEN imagery is loaded THEN the system SHALL segment the county from the multi-date NDVI
   stack and keep parcels of at least the minimum parcel size (default 0.3 ha).
2. WHEN parcels are extracted THEN each parcel SHALL have an ID that is unique within the run
   and an area in hectares computed in an equal-area projection.
3. WHEN parcels are extracted THEN the system SHALL flag each parcel as cropland when at least
   50% of its pixels are cropland in ESA WorldCover 2021.
4. WHEN parcels are extracted THEN the system SHALL display them on an interactive map together
   with the county boundary.

### Requirement 3: Classify the cropping pattern of each parcel

**User Story:** As an analyst, I want each cropland parcel labelled with what was grown in the
season, so that I can see what is planted where, including double cropping.

#### Acceptance Criteria

1. WHEN cropland parcels exist THEN the system SHALL assign each one exactly one pattern:
   `wheat_maize` (winter wheat followed by summer maize), `maize_single` (single-season maize),
   `wheat_single` (winter wheat without a following maize crop) or `other_crop`.
2. WHEN the highest class probability of a parcel is below the confidence threshold (default
   0.6) THEN the system SHALL label the parcel `unclassified` instead of guessing.
3. WHEN training data is built THEN the system SHALL derive labels only from historical crop
   maps, keep only parcels whose map fractions are pure (default at least 0.8 for present crops
   and at most 0.1 for absent crops) and whose NDVI curve agrees with the crop calendar, and
   SHALL log the number of samples per class.
4. WHEN TabPFN cannot be loaded THEN the system SHALL fall back to a gradient-boosting
   classifier and record which model was used in the report metadata.

### Requirement 4: Output a statistical report

**User Story:** As an analyst, I want per-crop statistics, so that the result can be used as a
planting-structure report and compared with statistical yearbooks.

#### Acceptance Criteria

1. WHEN classification completes THEN the system SHALL output a crop table with, for winter
   wheat, summer maize, single-season maize and other crops: sown area (ha), share of total
   sown area (%) and parcel count. A double-cropped parcel counts toward both winter wheat and
   summer maize, as in official sown-area statistics.
2. WHEN classification completes THEN the system SHALL output a pattern table with, for every
   pattern including `unclassified`: land area (ha), share of cropland (%) and parcel count.
3. WHEN the user downloads the report THEN the CSV files SHALL contain exactly the numbers
   shown in the app.
4. WHEN a table has a non-zero total THEN its shares SHALL sum to 100% within 0.01.

### Requirement 5: Cross-year validation

**User Story:** As a sceptical reviewer, I want to see how well the agent predicts a year it
was not trained on, so that I know how far to trust a current-season report.

#### Acceptance Criteria

1. WHEN historical maps exist for the validation year THEN the system SHALL train on the
   previous year, predict the validation year, and report parcel-level overall accuracy,
   per-class F1, the confusion matrix and the area difference per crop against the maps.
2. WHEN validation results are shown THEN the system SHALL state that the historical maps are
   model products and not ground truth.

### Requirement 6: Agent interface and run log

**User Story:** As a user of an AI assistant, I want to ask for a county report in chat, so that
I do not need to learn a GIS tool.

#### Acceptance Criteria

1. The system SHALL expose MCP tools to list counties, inspect inputs, run an analysis, fetch a
   report and explain a single parcel.
2. WHEN a pipeline step runs THEN the system SHALL append a structured event (step, status,
   message, details) to the run log, which the app displays and the MCP tools return.
3. WHEN the local historical crop maps are not available (for example on the hosted app) THEN
   the system SHALL still run live analyses for the demo counties with bundled training samples.

### Requirement 7: Submission complete

**User Story:** As a submitter, I want the repo to satisfy the Kiroween 2026 rules, so that the
entry is eligible.

#### Acceptance Criteria

1. The repository SHALL be public on GitHub, carry an OSI-approved license, and contain a
   `/.kiro` folder with specs, steering and hooks that is not listed in `.gitignore`.
2. All code, user-interface text and documentation SHALL be in English.
3. There SHALL be a working hosted app, a public demo video under 3 minutes, and a write-up on
   how Kiro was used.
4. Third-party data and any pre-existing code SHALL be disclosed with sources and licenses, and
   raw third-party datasets SHALL NOT be committed to the repository.
