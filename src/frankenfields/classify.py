"""Classifier wrapper: TabPFN v2 with a gradient-boosting fallback and a confidence threshold."""

from __future__ import annotations

import os

import numpy as np
import pandas as pd

from .config import PATTERNS, UNCLASSIFIED


def _device() -> str:
    try:
        import torch

        if torch.cuda.is_available():
            return "cuda"
        if torch.backends.mps.is_available():
            return "mps"
    except Exception:  # noqa: BLE001
        pass
    return "cpu"


class CropModel:
    def __init__(self, prefer: str = "tabpfn", n_estimators: int = 4, seed: int = 0, device: str | None = None):
        self.prefer = prefer
        self.n_estimators = n_estimators
        self.seed = seed
        self.device = device or _device()
        self.model = None
        self.name = ""
        self.features: list[str] = []
        self.classes_: list[str] = []
        self.fallback_reason = ""

    def fit(self, X: pd.DataFrame, y: pd.Series) -> "CropModel":
        self.features = list(X.columns)
        yv = y.astype(str).to_numpy()
        Xv = X.to_numpy(dtype=np.float32)
        if self.prefer == "tabpfn":
            try:
                from tabpfn import TabPFNClassifier
                import tabpfn

                if self.device == "cpu":
                    os.environ.setdefault("TABPFN_ALLOW_CPU_LARGE_DATASET", "1")
                self.model = TabPFNClassifier(n_estimators=self.n_estimators, device=self.device, random_state=self.seed,
                                              ignore_pretraining_limits=True)
                self.model.fit(Xv, yv)
                self.name = f"TabPFN {tabpfn.__version__} (n_estimators={self.n_estimators}, {self.device})"
            except Exception as exc:  # noqa: BLE001
                self.fallback_reason = f"TabPFN unavailable: {exc}"
                self.model = None
        if self.model is None:
            from sklearn.ensemble import HistGradientBoostingClassifier

            self.model = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.08, random_state=self.seed)
            self.model.fit(Xv, yv)
            self.name = "HistGradientBoosting (scikit-learn)"
        self.classes_ = [str(c) for c in self.model.classes_]
        return self

    def predict_proba_raw(self, X: pd.DataFrame, batch: int = 2000) -> pd.DataFrame:
        Xv = X[self.features].to_numpy(dtype=np.float32)
        parts = [self.model.predict_proba(Xv[i:i + batch]) for i in range(0, len(Xv), batch)] or [np.zeros((0, len(self.classes_)))]
        return pd.DataFrame(np.vstack(parts), columns=self.classes_, index=X.index)

    def predict_proba(self, X: pd.DataFrame, batch: int = 2000) -> pd.DataFrame:
        p = self.predict_proba_raw(X, batch)
        for c in PATTERNS:
            if c not in p:
                p[c] = 0.0
        return p[PATTERNS]


WINTER = ["ndvi_mar", "ndvi_apr", "ndvi_may", "ndvi_jun", "ndmi_mar", "ndmi_apr", "ndmi_may", "ndmi_jun",
          "ndvi_spring_max", "ndvi_may_minus_jun"]
SUMMER = ["ndvi_jun", "ndvi_jul", "ndvi_aug", "ndvi_sep", "ndmi_jun", "ndmi_jul", "ndmi_aug", "ndmi_sep",
          "ndvi_summer_max", "ndvi_aug_minus_jun"]
HAS_WHEAT = {"wheat_maize": 1, "wheat_single": 1, "maize_single": 0, "other_crop": 0}
HAS_MAIZE = {"wheat_maize": 1, "maize_single": 1, "wheat_single": 0, "other_crop": 0}


class SeasonalModel:
    """Two independent seasonal decisions combined into a cropping pattern.

    winter model: was there winter wheat? (March-June features only)
    summer model: was there maize? (June-September features only)
    p(wheat_maize) = p_w * p_m, p(wheat_single) = p_w * (1 - p_m), and so on. Keeping each
    decision on its own months stops the model from learning year-specific links between the
    seasons, which is what broke the single 4-class model across years.
    """

    def __init__(self, prefer: str = "tabpfn", n_estimators: int = 4, seed: int = 0, device: str | None = None):
        self.winter = CropModel(prefer, n_estimators, seed, device)
        self.summer = CropModel(prefer, n_estimators, seed, device)
        self.winter_cols, self.summer_cols = list(WINTER), list(SUMMER)
        self.features = sorted(set(WINTER) | set(SUMMER))
        self.classes_ = list(PATTERNS)

    @property
    def name(self) -> str:
        return f"Seasonal {self.winter.name}: winter wheat model + summer maize model"

    @property
    def fallback_reason(self) -> str:
        return self.winter.fallback_reason or self.summer.fallback_reason

    def use_features(self, cols: list[str]) -> "SeasonalModel":
        """Restrict the two seasonal models to the given feature columns."""
        win = ("mar", "apr", "may", "jun", "spring")
        sumr = ("jun", "jul", "aug", "sep", "summer")
        self.winter_cols = [c for c in cols if any(m in c for m in win)]
        self.summer_cols = [c for c in cols if any(m in c for m in sumr)]
        self.features = sorted(set(self.winter_cols) | set(self.summer_cols))
        return self

    def fit(self, X: pd.DataFrame, y: pd.Series) -> "SeasonalModel":
        y = y.astype(str)
        self.winter.fit(X[self.winter_cols], y.map(HAS_WHEAT).map({1: "wheat", 0: "no_wheat"}))
        self.summer.fit(X[self.summer_cols], y.map(HAS_MAIZE).map({1: "maize", 0: "no_maize"}))
        return self

    def season_proba(self, X: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
        pw = self.winter.predict_proba_raw(X[self.winter_cols])["wheat"]
        pm = self.summer.predict_proba_raw(X[self.summer_cols])["maize"]
        return pw, pm

    def predict_proba(self, X: pd.DataFrame, batch: int = 2000) -> pd.DataFrame:
        pw, pm = self.season_proba(X)
        return pd.DataFrame({"wheat_maize": pw * pm, "maize_single": (1 - pw) * pm,
                             "wheat_single": pw * (1 - pm), "other_crop": (1 - pw) * (1 - pm)}, index=X.index)[PATTERNS]


def apply_threshold(proba: pd.DataFrame, threshold: float) -> tuple[pd.Series, pd.Series]:
    """Pattern = argmax if its probability >= threshold, else 'unclassified'."""
    conf = proba.max(axis=1)
    best = proba.idxmax(axis=1).where(conf >= threshold, UNCLASSIFIED)
    return best.astype(str), conf.astype(float)


def make_model(kind: str, feature_cols: list[str], prefer: str = "tabpfn", seed: int = 0):
    """Factory used by the pipeline and validation so both always train the same model."""
    if kind == "seasonal":
        return SeasonalModel(prefer=prefer, seed=seed).use_features(feature_cols)
    m = CropModel(prefer=prefer, seed=seed)
    m.feature_subset = feature_cols
    return m
