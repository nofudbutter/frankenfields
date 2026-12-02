"""Settings, constants and class definitions."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DEMO_DIR = REPO_ROOT / "data" / "demo"

# Season: monthly composites from March to September of the harvest year.
MONTHS = [3, 4, 5, 6, 7, 8, 9]
MONTH_NAMES = {3: "Mar", 4: "Apr", 5: "May", 6: "Jun", 7: "Jul", 8: "Aug", 9: "Sep"}

# Cropping patterns predicted per cropland parcel.
PATTERNS = ["wheat_maize", "maize_single", "wheat_single", "other_crop"]
UNCLASSIFIED = "unclassified"
NON_CROPLAND = "non_cropland"
REPORT_PATTERNS = PATTERNS + [UNCLASSIFIED]

PATTERN_LABELS = {
    "wheat_maize": "Winter wheat -> summer maize",
    "maize_single": "Single-season maize",
    "wheat_single": "Winter wheat only",
    "other_crop": "Other crops",
    UNCLASSIFIED: "Unclassified (low confidence)",
    NON_CROPLAND: "Non-cropland",
}

PATTERN_COLORS = {  # RGB, muted and colour-blind safe
    "wheat_maize": (201, 163, 92),
    "maize_single": (92, 140, 122),
    "wheat_single": (184, 120, 98),
    "other_crop": (122, 132, 166),
    UNCLASSIFIED: (200, 200, 200),
    NON_CROPLAND: (150, 150, 150),
}

# Crops in the sown-area table and the patterns that contribute to each crop.
CROPS = {
    "winter_wheat": ["wheat_maize", "wheat_single"],
    "summer_maize": ["wheat_maize"],
    "single_season_maize": ["maize_single"],
    "other_crops": ["other_crop"],
}
CROP_LABELS = {
    "winter_wheat": "Winter wheat",
    "summer_maize": "Summer maize (after wheat)",
    "single_season_maize": "Single-season maize",
    "other_crops": "Other crops",
}

# Equal-area projection used for all reported areas (same definition as the crop maps).
ALBERS_CHINA = (
    "+proj=aea +lat_0=0 +lon_0=105 +lat_1=25 +lat_2=47 +x_0=0 +y_0=0 +datum=WGS84 +units=m +no_defs"
)

# Prefecture cities of Hebei (first four digits of the administrative code) and zones.
CITIES = {
    "1301": ("Shijiazhuang", "central_south"),
    "1302": ("Tangshan", "east"),
    "1303": ("Qinhuangdao", "east"),
    "1304": ("Handan", "central_south"),
    "1305": ("Xingtai", "central_south"),
    "1306": ("Baoding", "central_south"),
    "1307": ("Zhangjiakou", "north"),
    "1308": ("Chengde", "north"),
    "1309": ("Cangzhou", "southeast"),
    "1310": ("Langfang", "east"),
    "1311": ("Hengshui", "southeast"),
}
ZONES = {
    "central_south": "Central-south plain",
    "southeast": "Heilonggang low plain",
    "east": "East coastal plain",
    "north": "North mountains and plateau",
}

# Demo counties (2009 administrative codes).
DEMO_COUNTIES = ["130182", "130183", "130181", "130706"]


@dataclass
class Params:
    """Tunable pipeline parameters (defaults documented in design.md)."""

    resolution: float = 10.0
    max_cloud: float = 60.0
    dates_per_month: int = 3
    seg_scale: float = 150.0
    seg_sigma: float = 0.5
    seg_min_size: int = 50
    min_parcel_ha: float = 0.3
    cropland_min_frac: float = 0.5
    threshold: float = 0.6
    pure_present: float = 0.8
    pure_absent: float = 0.1
    other_absent: float = 0.05
    max_per_class: int = 400
    workers: int = 16
    seed: int = 0
    model: str = "4class"  # "seasonal" (winter + summer decisions) or "4class"
    feature_set: str = "raw+anom"  # see features.FEATURE_SETS


@dataclass
class Settings:
    """Local data locations. Only needed for building training samples and inspection."""

    boundary_dir: Path | None = None
    wheat_zip: Path | None = None
    maize_dir: Path | None = None
    cache_dir: Path = field(default_factory=lambda: REPO_ROOT / "cache")
    runs_dir: Path = field(default_factory=lambda: REPO_ROOT / "runs")

    @classmethod
    def load(cls) -> "Settings":
        cfg_path = Path(os.environ.get("FRANKENFIELDS_CONFIG", REPO_ROOT / "local_data.toml"))
        paths: dict = {}
        if cfg_path.exists():
            with open(cfg_path, "rb") as f:
                paths = tomllib.load(f).get("paths", {})

        def pick(key: str) -> Path | None:
            value = os.environ.get(f"FF_{key.upper()}", paths.get(key))
            return Path(value).expanduser() if value else None

        s = cls(boundary_dir=pick("boundary_dir"), wheat_zip=pick("wheat_zip"), maize_dir=pick("maize_dir"))
        if pick("cache_dir"):
            s.cache_dir = pick("cache_dir")
        if pick("runs_dir"):
            s.runs_dir = pick("runs_dir")
        s.cache_dir.mkdir(parents=True, exist_ok=True)
        return s

    @property
    def has_crop_maps(self) -> bool:
        return bool(self.wheat_zip and self.wheat_zip.exists() and self.maize_dir and self.maize_dir.exists())
