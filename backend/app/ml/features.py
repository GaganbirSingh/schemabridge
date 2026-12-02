"""Pair features: how similar are a source column and a target column?

The same code is used for training and for live predictions, so the model
always sees features computed the same way.
"""

from __future__ import annotations

import math

import numpy as np
from rapidfuzz import fuzz
from rapidfuzz.distance import JaroWinkler

from .profiling import DATE_KEYS, PATTERN_KEYS, ColumnProfile

TYPE_GROUPS = {
    "integer": "number", "decimal": "number", "date": "time", "timestamp": "time",
    "boolean": "bool", "text": "text",
}

BASE_FEATURES = [
    "name_ratio", "name_token_set", "name_partial", "name_jw", "token_jaccard",
    "concept_jaccard", "concept_any", "last_token_match", "src_known", "tgt_known",
    "type_equal", "type_group_equal", "both_date", "both_numeric",
    "null_diff", "unique_diff", "len_diff", "len_std_diff",
    "pattern_l1", "pattern_cos", "same_top_pattern",
    "value_jaccard", "value_containment", "digit_overlap",
    "range_overlap", "char_mix_l1", "case_diff", "distinct_ratio",
]
RANK_FEATURES = ["name_gap_row", "name_gap_col", "value_gap_row", "pattern_gap_row"]
FEATURES = BASE_FEATURES + RANK_FEATURES


def _jaccard(a: set, b: set) -> float:
    if not a and not b:
        return 0.0
    return len(a & b) / len(a | b)


def _range_overlap(a: ColumnProfile, b: ColumnProfile) -> float:
    if a.num_min is None or b.num_min is None:
        return 0.0
    lo, hi = max(a.num_min, b.num_min), min(a.num_max, b.num_max)
    span = max(a.num_max, b.num_max) - min(a.num_min, b.num_min)
    if span <= 0:
        return 1.0 if lo <= hi else 0.0
    return max(0.0, hi - lo) / span


def _top_pattern(p: ColumnProfile) -> str:
    best = max(PATTERN_KEYS, key=lambda k: p.patterns.get(k, 0.0))
    return best if p.patterns.get(best, 0.0) > 0.5 else "none"


def pair_features(s: ColumnProfile, t: ColumnProfile) -> dict[str, float]:
    sn, tn = " ".join(s.tokens), " ".join(t.tokens)
    s_compact, t_compact = "".join(s.tokens), "".join(t.tokens)
    sw = {x for x in s.tokens if not x.isdigit()}
    tw = {x for x in t.tokens if not x.isdigit()}
    sc, tc = set(s.concepts), set(t.concepts)

    pv = np.array([s.patterns.get(k, 0.0) for k in PATTERN_KEYS])
    qv = np.array([t.patterns.get(k, 0.0) for k in PATTERN_KEYS])
    denom = (np.linalg.norm(pv) * np.linalg.norm(qv)) or 1.0

    sv, tv = set(s.top_values), set(t.top_values)
    containment = len(sv & tv) / min(len(sv), len(tv)) if sv and tv else 0.0
    sd, td = set(s.digit_values), set(t.digit_values)

    s_date = max(s.patterns.get(k, 0) for k in DATE_KEYS) > 0.6
    t_date = max(t.patterns.get(k, 0) for k in DATE_KEYS) > 0.6

    s_last = [x for x in s.tokens if not x.isdigit()][-1:]
    t_last = [x for x in t.tokens if not x.isdigit()][-1:]

    return {
        "name_ratio": fuzz.ratio(sn, tn) / 100,
        "name_token_set": fuzz.token_set_ratio(sn, tn) / 100,
        "name_partial": fuzz.partial_ratio(s_compact, t_compact) / 100 if s_compact and t_compact else 0.0,
        "name_jw": JaroWinkler.similarity(s_compact, t_compact),
        "token_jaccard": _jaccard(sw, tw),
        "concept_jaccard": _jaccard(sc, tc),
        "concept_any": float(bool(sc & tc)),
        "last_token_match": float(bool(s_last) and s_last == t_last),
        "src_known": s.known_ratio,
        "tgt_known": t.known_ratio,
        "type_equal": float(s.inferred_type == t.inferred_type),
        "type_group_equal": float(TYPE_GROUPS[s.inferred_type] == TYPE_GROUPS[t.inferred_type]),
        "both_date": float(s_date and t_date),
        "both_numeric": float(s.numeric_ratio > 0.8 and t.numeric_ratio > 0.8),
        "null_diff": abs(s.null_rate - t.null_rate),
        "unique_diff": abs(s.unique_ratio - t.unique_ratio),
        "len_diff": abs(s.mean_len - t.mean_len) / max(s.mean_len, t.mean_len, 1.0),
        "len_std_diff": abs(s.std_len - t.std_len) / max(s.std_len, t.std_len, 1.0),
        "pattern_l1": float(np.abs(pv - qv).sum()) / len(PATTERN_KEYS),
        "pattern_cos": float(pv @ qv / denom),
        "same_top_pattern": float(_top_pattern(s) == _top_pattern(t) != "none"),
        "value_jaccard": _jaccard(sv, tv),
        "value_containment": containment,
        "digit_overlap": _jaccard(sd, td),
        "range_overlap": _range_overlap(s, t),
        "char_mix_l1": float(sum(abs(a - b) for a, b in zip(s.char_mix, t.char_mix))),
        "case_diff": abs(s.upper_ratio - t.upper_ratio),
        "distinct_ratio": min(s.distinct, t.distinct) / max(s.distinct, t.distinct, 1),
    }


def feature_matrix(src: list[ColumnProfile], tgt: list[ColumnProfile]) -> np.ndarray:
    """Returns an array of shape (len(src), len(tgt), len(FEATURES))."""
    ns, nt = len(src), len(tgt)
    base = np.zeros((ns, nt, len(BASE_FEATURES)), dtype=np.float32)
    for i, s in enumerate(src):
        for j, t in enumerate(tgt):
            f = pair_features(s, t)
            base[i, j] = [f[k] for k in BASE_FEATURES]

    idx = {k: n for n, k in enumerate(BASE_FEATURES)}
    name = 0.5 * base[:, :, idx["name_token_set"]] + 0.5 * base[:, :, idx["concept_jaccard"]]
    value = np.maximum(base[:, :, idx["value_containment"]], base[:, :, idx["digit_overlap"]])
    pattern = base[:, :, idx["pattern_cos"]]

    def gap_row(m: np.ndarray) -> np.ndarray:
        best = m.max(axis=1, keepdims=True) if nt else m
        return m - best

    def gap_col(m: np.ndarray) -> np.ndarray:
        best = m.max(axis=0, keepdims=True) if ns else m
        return m - best

    rank = np.stack([gap_row(name), gap_col(name), gap_row(value), gap_row(pattern)], axis=-1)
    return np.concatenate([base, rank.astype(np.float32)], axis=-1)


def signal_groups(feats: np.ndarray) -> dict[str, float]:
    """Human-readable evidence for one pair (shown in the review screen)."""
    f = dict(zip(FEATURES, feats.tolist()))
    name = max(f["name_token_set"], f["concept_jaccard"], f["name_jw"] * 0.9)
    values = max(f["value_containment"], f["digit_overlap"], f["range_overlap"] * 0.8)
    fmt = 0.6 * f["pattern_cos"] + 0.4 * (1 - min(1.0, f["len_diff"]))
    stats = 1 - min(1.0, (f["null_diff"] + f["unique_diff"]) / 2)
    return {
        "name": round(float(name), 3),
        "values": round(float(values), 3),
        "format": round(float(fmt), 3),
        "stats": round(float(stats), 3),
        "type_match": bool(f["type_group_equal"]),
    }


def safe(x: float) -> float:
    return 0.0 if x is None or (isinstance(x, float) and math.isnan(x)) else x
