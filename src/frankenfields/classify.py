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

    def predict_proba(self, X: pd.DataFrame, batch: int = 2000) -> pd.DataFrame:
        Xv = X[self.features].to_numpy(dtype=np.float32)
        parts = [self.model.predict_proba(Xv[i:i + batch]) for i in range(0, len(Xv), batch)] or [np.zeros((0, len(self.classes_)))]
        p = pd.DataFrame(np.vstack(parts), columns=self.classes_, index=X.index)
        for c in PATTERNS:
            if c not in p:
                p[c] = 0.0
        return p[PATTERNS]


def apply_threshold(proba: pd.DataFrame, threshold: float) -> tuple[pd.Series, pd.Series]:
    """Pattern = argmax if its probability >= threshold, else 'unclassified'."""
    conf = proba.max(axis=1)
    best = proba.idxmax(axis=1).where(conf >= threshold, UNCLASSIFIED)
    return best.astype(str), conf.astype(float)
