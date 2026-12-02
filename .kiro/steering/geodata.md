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
- Sentinel-2 L2A from Earth Search: reflectance = DN * scale + offset from the asset's
  `raster:bands`. Processing baseline 04.00+ carries offset -0.1; ignoring it pushes NDVI down
  by about 0.15. DN 0 is nodata.
- Mask SCL classes 0, 1, 3, 8, 9, 10, 11 before compositing.
- Report areas in hectares computed in an equal-area projection, not from UTM pixel counts.
- The crop maps have no nodata value: 0 means "not this crop" inside the province and also
  "outside the map". Only use them inside their province footprint.
- Shapefile attribute names are the schema: county layers have `ctycode`; the first six digits
  are the administrative code, the first four identify the prefecture city.
