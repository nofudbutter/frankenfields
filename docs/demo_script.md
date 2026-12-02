# Demo video script (target 2:45, hard limit 3:00)

Recorded automatically with `scripts/record_demo.py` (app scenes) plus one short Kiro screen
capture (scene 6). Narration is generated from the lines below.

| # | Time | Screen | Narration |
|---|---|---|---|
| 1 | 0:00-0:18 | App opens on Gaocheng, 2026 season map | Hebei grows a quarter of China's wheat. Officials and insurers need this season's crop areas per county, but national 30 metre crop maps stop at 2020, and statistics arrive late, without a map. FrankenFields is an agent that writes that report from free satellite data. |
| 2 | 0:18-0:40 | Data tab: inputs table, CRS column | It stitches together things that were never meant to meet: 2009 county shapefiles, 2020 crop maps in a different Albers projection, live Sentinel-2 imagery streamed from AWS, a 2021 land cover map, and TabPFN, a transformer pretrained on synthetic tables. The agent checks every input and logs every reprojection. |
| 3 | 0:40-1:20 | Map tab: NDVI overlay toggle, click a gold parcel, inspector curve, threshold slider | The county is cut into about thirty thousand field parcels. In the North China Plain one field grows two crops a year, so the agent decides per season: winter wheat from March to June, maize from June to September. This parcel greens in April, is harvested in June, and greens again in August: wheat, then maize. Raise the confidence threshold and uncertain parcels are reported as unclassified instead of guessed. |
| 4 | 1:20-1:45 | Report tab, CSV download | The report gives sown area per crop, the way statistical yearbooks count double cropping, and land area per cropping pattern. The CSV contains exactly the numbers on screen. |
| 5 | 1:45-2:10 | Validation tab, then Agent log | No field samples were used: old crop maps are the teachers. Trained only on 2019 and tested on 2020, the agent agrees with the 2020 maps on most parcels, and the log shows every decision, including the problems it found in the data. |
| 6 | 2:10-2:40 | Kiro IDE: chat calls the FrankenFields MCP tools; spec, steering and hooks in the file tree | It was built with Kiro. A spec drove every change, steering files hold the geodata rules we learned the hard way, hooks block any commit with failing tests or non-English text, and an MCP server lets you ask Kiro for a county report in plain language. |
| 7 | 2:40-2:50 | App map, title | FrankenFields: old maps, new satellites, one report. |
