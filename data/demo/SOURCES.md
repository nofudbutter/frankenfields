# Data sources and what is bundled here

Nothing in this folder is a copy of a third-party dataset. It holds small derived artifacts so
the hosted app can show results and run live analyses without the original inputs.

| Input | Used for | Source and license | In this repo |
|---|---|---|---|
| Sentinel-2 L2A (Copernicus) | Monthly NDVI/NDMI composites | Copernicus Sentinel data 2019-2026, free and open; streamed from the [Earth Search STAC catalog](https://earth-search.aws.element84.com/v1) (AWS Open Data, Element 84) | Per-parcel monthly index values, NDVI preview images (`*/2026/ndvi_rgb.png`). Contains modified Copernicus Sentinel data. |
| ESA WorldCover 10 m 2021 v200 | Cropland mask | (c) ESA WorldCover project 2021, CC BY 4.0, [doi:10.5281/zenodo.7254221](https://doi.org/10.5281/zenodo.7254221) | Per-parcel cropland fraction only |
| 30 m winter wheat maps of China, 2016-2020 | Weak labels for the 2019 and 2020 training seasons | Local copy supplied by the project team. Likely from the Dong et al. family of products ([ESSD 12, 3081, 2020](https://essd.copernicus.org/articles/12/3081/2020/)); confirm against your download source | Per-parcel wheat fraction and the derived training label in `training_*.parquet` |
| 30 m maize maps of China, 2016-2020 (22 provinces) | Weak labels for the 2019 and 2020 training seasons | Local copy supplied by the project team. Likely "A 30 m Resolution Distribution Map of Maize for China Based on Landsat and Sentinel Images" (Journal of Remote Sensing, 2022); confirm against your download source | Per-parcel maize fraction and the derived training label |
| 2009 administrative boundaries (county level) | County outlines, names, codes | Local shapefiles supplied by the project team (ArcGIS 9.2 era, Albers 25/48) | Simplified outlines of the 4 demo counties with English names (`hebei_demo_counties.geojson`) |
| TabPFN v2 (Prior Labs) | Classifier | `tabpfn==2.2.1`, Prior Labs License (Apache 2.0 with attribution); weights downloaded at first use | Not bundled |

Derived statistics:

- `hebei_county_map_stats_2020.csv`: 2020 wheat, maize and wheat-and-maize area per county,
  computed from the two crop maps (pixel counts x 0.09 ha).
- `<county>/training_samples.parquet`, `training_pool.parquet`: weak-labelled parcels
  (features from Sentinel-2, label from the crop maps).
- `<county>/2026/`: analysis outputs (parcels, CSV reports, run log, metadata).
- `<county>/validation_*.json`: cross-year validation results.
