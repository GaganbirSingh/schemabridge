"""Dependency-light inference for the trained gradient-boosted trees.

Training uses scikit-learn. For serving we export every tree to plain numpy
arrays, so the web app needs only numpy (no scikit-learn / scipy), which keeps
the serverless bundle small. `export()` runs at training time; `TreeModel`
reproduces `predict_proba` exactly.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np


def export(clf, path: Path, **meta) -> None:
    """Flatten a fitted binary HistGradientBoostingClassifier into arrays."""
    feats, thr, left, right, leaf, value, miss, starts = [], [], [], [], [], [], [], []
    offset = 0
    for iteration in clf._predictors:
        (tree,) = iteration  # binary classification: one tree per iteration
        nodes = tree.nodes
        if np.any(nodes["is_categorical"]):
            raise ValueError("categorical splits are not supported by the exporter")
        starts.append(offset)
        feats.append(nodes["feature_idx"].astype(np.int32))
        thr.append(nodes["num_threshold"].astype(np.float64))
        left.append(nodes["left"].astype(np.int32))
        right.append(nodes["right"].astype(np.int32))
        leaf.append(nodes["is_leaf"].astype(bool))
        value.append(nodes["value"].astype(np.float64))
        miss.append(nodes["missing_go_to_left"].astype(bool))
        offset += len(nodes)
    np.savez_compressed(
        path,
        feature=np.concatenate(feats), threshold=np.concatenate(thr), left=np.concatenate(left),
        right=np.concatenate(right), is_leaf=np.concatenate(leaf), value=np.concatenate(value),
        missing_left=np.concatenate(miss), starts=np.array(starts, dtype=np.int64),
        baseline=np.array(float(np.ravel(clf._baseline_prediction)[0])),
        meta_keys=np.array(list(meta.keys())), meta_values=np.array([str(v) for v in meta.values()]),
    )


class TreeModel:
    def __init__(self, path: Path):
        z = np.load(path, allow_pickle=False)
        self.feature, self.threshold = z["feature"], z["threshold"]
        self.left, self.right, self.is_leaf = z["left"], z["right"], z["is_leaf"]
        self.value, self.missing_left, self.starts = z["value"], z["missing_left"], z["starts"]
        self.baseline = float(z["baseline"])
        self.meta = dict(zip(z["meta_keys"].tolist(), z["meta_values"].tolist()))

    def raw(self, X: np.ndarray) -> np.ndarray:
        X = np.asarray(X, dtype=np.float64)
        n = X.shape[0]
        out = np.full(n, self.baseline)
        rows = np.arange(n)
        for start in self.starts:
            node = np.full(n, start, dtype=np.int64)
            while True:
                active = ~self.is_leaf[node]
                if not active.any():
                    break
                a = node[active]
                x = X[rows[active], self.feature[a]]
                go_left = np.where(np.isnan(x), self.missing_left[a], x <= self.threshold[a])
                node[active] = start + np.where(go_left, self.left[a], self.right[a])
            out += self.value[node]
        return out

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        p = 1.0 / (1.0 + np.exp(-self.raw(X)))
        return np.column_stack([1 - p, p])


def linear_sum_assignment(cost: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Minimum-cost assignment (Hungarian algorithm with potentials, O(n^2 m)).

    Same contract as scipy.optimize.linear_sum_assignment for rectangular
    matrices: returns (row_ind, col_ind) sorted by row.
    """
    cost = np.asarray(cost, dtype=np.float64)
    if cost.size == 0:
        return np.array([], dtype=int), np.array([], dtype=int)
    transposed = cost.shape[0] > cost.shape[1]
    if transposed:
        cost = cost.T
    n, m = cost.shape  # n <= m
    INF = float("inf")
    u, v = np.zeros(n + 1), np.zeros(m + 1)
    p = np.zeros(m + 1, dtype=int)  # p[j] = row (1-based) matched to column j
    way = np.zeros(m + 1, dtype=int)
    for i in range(1, n + 1):
        p[0] = i
        j0 = 0
        minv = np.full(m + 1, INF)
        used = np.zeros(m + 1, dtype=bool)
        while True:
            used[j0] = True
            i0 = p[j0]
            cur = cost[i0 - 1] - u[i0] - v[1:]
            free = ~used[1:]
            better = free & (cur < minv[1:])
            minv[1:][better] = cur[better]
            way[1:][better] = j0
            cand = np.where(free, minv[1:], INF)
            j1 = int(np.argmin(cand)) + 1
            delta = cand[j1 - 1]
            used_idx = np.nonzero(used)[0]
            u[p[used_idx]] += delta
            v[used_idx] -= delta
            minv[1:][free] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break
    rows, cols = [], []
    for j in range(1, m + 1):
        if p[j]:
            rows.append(p[j] - 1)
            cols.append(j - 1)
    rows, cols = np.array(rows), np.array(cols)
    if transposed:
        rows, cols = cols, rows
    order = np.argsort(rows)
    return rows[order], cols[order]
