# How FrankenFields was built with Kiro

Everything in this repository was built in Kiro IDE during the Kiroween 2026 submission period,
in about two and a half days. The starting point was a short plan from the research team: "an
agent that reads imagery and boundaries, extracts parcels, classifies crops and outputs a CSV;
Hebei; winter wheat and summer maize". The plan left the data formats blank and the class
design open.

## 1. Spec-driven development, with the spec changed by evidence

The spec lives in [`.kiro/specs/crop-structure-agent/`](../.kiro/specs/crop-structure-agent/):
`requirements.md` (EARS acceptance criteria), `design.md`, `tasks.md`.

Kiro wrote the first version from the team's plan, then rewrote parts of it as checks of the
real data came back. Each change below started as a finding, became a spec edit, then code and
a test:

| Finding (how Kiro found it) | Spec change |
|---|---|
| In the 2020 maps, 70% of Hebei's wheat area is also maize (pixel overlap of the two national maps) | Requirement 3: classify cropping patterns (`wheat_maize`, `maize_single`, `wheat_single`, `other_crop`), not "wheat or maize"; Requirement 4: report sown area like the statistical yearbooks |
| Boundaries use Albers 25/48, crop maps Albers 25/47; mixing them shifts fields by 2-3 km | Requirement 1.3: explicit reprojection, logged; steering rule in `geodata.md`; test `test_albers_variants_are_detected_and_matter` |
| Earth Search lists a -0.1 reflectance offset for scenes it has already harmonized; applying it gave NDVI > 1 over wheat (found by comparing paired `_0_`/`_1_` items of the same date) | Requirement 1.4 rewritten: apply the offset exactly once and trust the catalog flag; test `test_scale_offset_rules` |
| Some 2019 dates are hazy but not flagged by the scene classification (red DN > 1200 over green wheat) | Design: maximum-NDVI monthly composites instead of medians; test `test_max_ndvi_composite_skips_hazy_and_missing` |
| Segmentation at scale 60 split strip fields into slivers; 300+ merged strips with different crops (side-by-side images) | Design: Felzenszwalb scale 150 |
| Year-out validation collapsed in one county (agreement 0.35): parcels the maize map called "wheat only" were green all summer, i.e. map errors used as labels | Design: "wheat only" labels must have a bare summer; features relative to the county-season median; a per-season two-model variant was tested and dropped. Agreement became 0.84-0.88 in all three counties |

## 2. Steering

[`.kiro/steering/`](../.kiro/steering/) keeps Kiro's answers aligned with the project:

- `product.md` (always): users, problem, v1 scope, "no Google Earth Engine", "every number in
  the app comes from the CSV table".
- `tech.md` (always): stack, commands, English-only rule, never commit raw third-party data.
- `geodata.md` (fileMatch `src/frankenfields/**/*.py`): the traps above, written as rules, so
  every later edit to pipeline code is made with them in context.
- `structure.md` (always): layout and the "spec first, then tasks, then code" workflow.

The most useful one was `geodata.md`: each rule is a bug that was found once and never came back.

## 3. Hooks

[`.kiro/hooks/`](../.kiro/hooks/):

- **English-only and tests before commit** (`PreToolUse`): any `git commit` the agent runs is
  blocked unless `scripts/check_english.py` (no CJK characters in code, UI, docs or bundled
  demo text) and the offline test suite pass. The source data is Chinese (place names, folder
  names), so this rule is easy to break by accident; the hook makes it impossible.
- **Check pipeline code after edits** (`PostFileSave` on Python files): reminds the agent to run
  the checks and keep the geodata rules.
- **Keep the spec consistent** (`PostFileSave` on spec files): re-checks requirements, design
  and tasks against each other.
- **Spec progress at session start** (`SessionStart`): prints task progress, the next open
  task and hours left before the deadline.

## 4. MCP: Kiro is the agent's chat interface

[`src/frankenfields/mcp_server.py`](../src/frankenfields/mcp_server.py), registered in
[`.kiro/settings/mcp.json`](../.kiro/settings/mcp.json), exposes the pipeline as tools:
`list_counties`, `inspect_inputs`, `run_analysis`, `get_report`, `explain_parcel`, `run_log`,
`validation_results`. In Kiro chat you can ask "give me the 2026 crop report for Gaocheng and
explain why parcel 1200 is double-cropped", and Kiro calls the tools and answers with the
county's numbers. Without MCP the "agent" would have needed its own LLM API key and chat UI.

## 5. Property-based testing

[`tests/test_report.py`](../tests/test_report.py) and
[`tests/test_geodata.py`](../tests/test_geodata.py) use Hypothesis for the invariants the
requirements state:

1. Pattern shares and crop shares each sum to 100% within 0.01 (Requirement 4.4). This failed
   with naive rounding (5 rows x 0.005 error), which led to largest-remainder rounding.
2. Crop sown areas equal the sums of the matching pattern land areas (Requirement 4.1).
3. CSV written and read back equals the in-app table (Requirement 4.3).
4. Raising the confidence threshold never decreases the number of unclassified parcels
   (Requirement 3.2).
5. `bincount` zonal means equal a naive per-parcel mean (Requirement 2.2).

## 6. Sub-agents

Kiro's `introspect` sub-agent was used to confirm current Kiro formats (hook JSON schema, MCP
launch directory, steering front matter) before writing `/.kiro`, so the folder works when a
judge opens the repo.

## What worked best

Letting measurements change the spec. The two biggest quality jumps (cropping patterns instead
of crops, and the per-season model) came from validation results that contradicted the first
design, and the spec made each change explicit instead of a silent code edit.
