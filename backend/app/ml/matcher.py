"""Live matching: profiles in, ranked one-to-one matches with evidence out."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import numpy as np

from .features import FEATURES, feature_matrix, signal_groups
from .profiling import ColumnProfile
from .treemodel import TreeModel, linear_sum_assignment

ARTIFACTS = Path(__file__).parent / "artifacts"
MODEL_PATH = ARTIFACTS / "model.npz"  # trees exported to numpy arrays (see treemodel.py)
CARD_PATH = ARTIFACTS / "model_card.json"

AUTO_THRESHOLD = 0.85


@lru_cache(maxsize=1)
def load_model():
    tm = TreeModel(MODEL_PATH)
    assert tm.meta.get("features") == ",".join(FEATURES), "model was trained with a different feature set"
    return {"model": tm, "threshold": float(tm.meta["threshold"]), "version": tm.meta["version"]}


def model_card() -> dict:
    return json.loads(CARD_PATH.read_text())


def score_matrix(src: list[ColumnProfile], tgt: list[ColumnProfile], model=None) -> tuple[np.ndarray, np.ndarray]:
    X = feature_matrix(src, tgt)
    if not src or not tgt:
        return np.zeros((len(src), len(tgt))), X
    clf = model or load_model()["model"]
    p = clf.predict_proba(X.reshape(-1, X.shape[-1]))[:, 1].reshape(len(src), len(tgt))
    return p, X


def assign(p: np.ndarray, threshold: float) -> dict[int, int]:
    """Best one-to-one assignment (Hungarian algorithm), dropping weak pairs."""
    if p.size == 0:
        return {}
    cost = -np.log(np.clip(p, 1e-6, 1.0))
    rows, cols = linear_sum_assignment(cost)
    return {int(i): int(j) for i, j in zip(rows, cols) if p[i, j] >= threshold}


def match(src: list[ColumnProfile], tgt: list[ColumnProfile]) -> list[dict]:
    bundle = load_model()
    threshold = bundle["threshold"]
    p, X = score_matrix(src, tgt, bundle["model"])
    chosen = assign(p, threshold)
    results = []
    for i, s in enumerate(src):
        order = np.argsort(-p[i]) if len(tgt) else []
        alternatives = [
            {"target": tgt[j].name, "score": round(float(p[i, j]), 4)} for j in list(order)[:3]
        ]
        if i in chosen:
            j = chosen[i]
            score = float(p[i, j])
            results.append({
                "source": s.name,
                "target": tgt[j].name,
                "score": round(score, 4),
                "status": "auto" if score >= AUTO_THRESHOLD else "review",
                "signals": signal_groups(X[i, j]),
                "alternatives": alternatives,
            })
        else:
            best = int(order[0]) if len(tgt) else None
            results.append({
                "source": s.name,
                "target": None,
                "score": round(float(p[i, best]), 4) if best is not None else 0.0,
                "status": "unmatched",
                "signals": signal_groups(X[i, best]) if best is not None else None,
                "alternatives": alternatives,
            })
    return results


def pair_detail(s: ColumnProfile, t: ColumnProfile, src_all: list[ColumnProfile], tgt_all: list[ColumnProfile]) -> dict:
    """Score one specific pair (used when a person remaps a column by hand)."""
    p, X = score_matrix(src_all, tgt_all)
    i = [c.name for c in src_all].index(s.name)
    j = [c.name for c in tgt_all].index(t.name)
    return {"score": round(float(p[i, j]), 4), "signals": signal_groups(X[i, j])}
