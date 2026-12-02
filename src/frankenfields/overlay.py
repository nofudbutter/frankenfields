"""Small map overlays for the app: false-colour NDVI (April / June / August as RGB) in EPSG:4326."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image
from rasterio.enums import Resampling
from rasterio.warp import calculate_default_transform, reproject

from .imagery import Composites


def ndvi_rgb_png(comp: Composites, inside: np.ndarray, out_png: Path, max_side: int = 1800) -> Path:
    """Wheat->maize fields look magenta (green in April and August, bare in June)."""
    chans = []
    for m in (4, 6, 8):
        a = comp.ndvi[comp.months.index(m)].astype(np.float32)
        chans.append(np.clip((a + 0.05) / 0.95, 0, 1))
    rgb = np.stack(chans)
    valid = np.isfinite(rgb).all(axis=0) & inside
    rgb = np.where(valid, rgb, 0)
    alpha = valid.astype(np.float32)
    src = np.concatenate([rgb, alpha[None]]).astype(np.float32)
    g = comp.grid
    left, bottom, right, top = g.bounds
    scale = max(g.width, g.height) / max_side
    dst_t, w, h = calculate_default_transform(g.crs, "EPSG:4326", g.width, g.height, left, bottom, right, top)
    w2, h2 = int(w / max(scale, 1)), int(h / max(scale, 1))
    dst_t = dst_t * dst_t.scale(w / w2, h / h2)
    dst = np.zeros((4, h2, w2), dtype=np.float32)
    reproject(src, dst, src_transform=g.transform, src_crs=g.crs, dst_transform=dst_t, dst_crs="EPSG:4326",
              resampling=Resampling.average)
    img = (np.clip(dst, 0, 1) * 255).astype(np.uint8)
    img[3] = np.where(img[3] > 127, 235, 0)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.moveaxis(img, 0, -1), "RGBA").save(out_png, optimize=True)
    bounds = [dst_t.c, dst_t.f + dst_t.e * h2, dst_t.c + dst_t.a * w2, dst_t.f]
    out_png.with_suffix(".json").write_text(json.dumps({"bounds": bounds, "bands": "NDVI Apr, Jun, Aug"}))
    return out_png
