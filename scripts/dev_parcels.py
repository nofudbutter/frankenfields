"""Developer check: parcels + weak labels for one cached county season; writes preview PNGs."""
import sys, time
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from frankenfields.config import Params, Settings
from frankenfields.labels import describe_labels, map_fractions, weak_labels
from frankenfields.pipeline import parcelize
from frankenfields.regions import get_county
from frankenfields.runlog import RunLog

code, year = sys.argv[1], int(sys.argv[2])
scale = float(sys.argv[3]) if len(sys.argv) > 3 else 60.0
s = Settings.load(); p = Params(seg_scale=scale)
log = RunLog(on_event=lambda e: print(f"[{e.status}] {e.step}: {e.message}", flush=True))
c = get_county(code, s)
t = time.time(); pz = parcelize(c, year, p, s, log); print(f"parcelize {time.time()-t:.0f}s")
tab = pz.table
print("parcel area ha quantiles:", tab.area_ha.quantile([.1,.25,.5,.75,.9,.99]).round(2).to_dict())
fr = map_fractions(pz.labels, pz.grid, len(tab), s, year, log)
lab = weak_labels(fr, tab, tab.is_cropland, p)
print("weak labels:", describe_labels(lab))
crop = tab.is_cropland
print("cropland parcels:", int(crop.sum()), "mean wheat frac", round(float(fr.wheat_frac[crop].mean()),3), "maize", round(float(fr.maize_frac[crop].mean()),3))
# preview: window of 6 km x 6 km near the county centre
H, W = pz.labels.shape; r0, c0 = H//2 - 300, W//2 - 300
sl = (slice(r0, r0+600), slice(c0, c0+600))
fig, ax = plt.subplots(1, 3, figsize=(18, 6.4))
comp = pz.comp
rgb = np.dstack([comp.ndvi[comp.months.index(m)][sl] for m in (4, 6, 8)])
ax[0].imshow(np.clip((rgb + 0.1) / 1.0, 0, 1)); ax[0].set_title("NDVI Apr / Jun / Aug as RGB")
from skimage.segmentation import find_boundaries
b = find_boundaries(pz.labels[sl])
over = np.clip((rgb + 0.1) / 1.0, 0, 1).copy(); over[b] = [1, 0, 0]
ax[1].imshow(over); ax[1].set_title(f"Parcels (scale={scale:.0f})")
cmap = {"wheat_maize": (0.91,0.77,0.42), "maize_single": (0.16,0.62,0.56), "wheat_single": (0.96,0.64,0.38), "other_crop": (0.51,0.41,0.8)}
img = np.ones(rgb.shape) * 0.15
labwin = pz.labels[sl]
for k, v in lab.dropna().items():
    pass
lab_arr = np.array([None] + list(lab.reindex(range(1, len(tab)+1)).values), dtype=object)
L = lab_arr[labwin]
for cls, col in cmap.items():
    img[L == cls] = col
img[b] = [0, 0, 0]
ax[2].imshow(img); ax[2].set_title("Weak labels from the 2020 maps (pure parcels only)")
for a in ax: a.axis("off")
fig.tight_layout(); fig.savefig(f"/tmp/ff_preview_{code}_{year}_{int(scale)}.png", dpi=80)
print("saved preview")
