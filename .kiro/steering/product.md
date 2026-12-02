---
inclusion: always
---

# Product

FrankenFields is an AI agent that writes a planting-structure report for a county in Hebei,
China: which parcels grew winter wheat, summer maize after wheat, single-season maize or other
crops in a season, with sown areas, shares and parcel counts.

- Users: county agriculture bureaus, crop insurers, grain analysts and researchers who need
  current-season crop areas before official statistics are published, and a map behind the
  numbers.
- Problem: national 30 m crop maps stop at 2020, statistics are annual, delayed and come without
  maps; field surveys are expensive.
- Approach: old crop maps teach a tabular foundation model what wheat and maize look like in
  free Sentinel-2 time series, then the model reports on a season no map covers.
- Hackathon: Kiroween 2026, Frankenstein category. Deadline Friday 2026-12-04 14:00 PT.

Scope rules for v1:
- One province (Hebei), crops winter wheat and maize. Do not add provinces or crop classes.
- No Google Earth Engine. Imagery comes from the public Earth Search STAC catalog.
- Every number shown in the app must come from the same table that is written to CSV.
- Be honest about accuracy: historical maps are model products, not ground truth.
