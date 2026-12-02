---
inclusion: fileMatch
fileMatchPattern: "src/frankenfields/**/*.py"
---

# Geodata rules

These rules exist because each of them caused, or nearly caused, a silent error in this data.

- Never assume two "Albers" CRSs are the same. The boundary shapefiles use standard parallels
  25°/48°; the crop maps use 25°/47°. Treating them as equal shifts features by 2-3 km in Hebei.
  Always reproject with the CRS read from each file.
- Work on one target grid per run: UTM zone of the county centroid, 10 m pixels. Warp everything
  onto it (nearest for categories, bilinear for reflectance).
- Sentinel-2 L2A from Earth Search: reflectance = DN * 1e-4. Processing baseline 04.00+ adds
  +1000 to raw DNs, but Earth Search already harmonizes those scenes and sets
  `earthsearch:boa_offset_applied: true` while `raster:bands` still lists offset -0.1. Applying
  that offset again sends red reflectance below zero and NDVI to ~1. Trust the catalog flag,
  and verify with data (dark wheat pixels in April have red DN ~250-500). DN 0 is nodata.
- The SCL misses haze (red DN > 1200 over green wheat on some 2019 dates). Monthly composites
  use the maximum-NDVI observation, which haze cannot win.
- Mask SCL classes 0, 1, 3, 8, 9, 10, 11 before compositing.
- Report areas in hectares computed in an equal-area projection, not from UTM pixel counts.
- The crop maps have no nodata value: 0 means "not this crop" inside the province and also
  "outside the map". Only use them inside their province footprint.
- Shapefile attribute names are the schema: county layers have `ctycode`; the first six digits
  are the administrative code, the first four identify the prefecture city.
