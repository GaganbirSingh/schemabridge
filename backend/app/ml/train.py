"""Train and evaluate the SchemaBridge matching model.

    python -m app.ml.train

1. Generate synthetic legacy/modern table pairs (generator.py).
2. Profile every column and compute pair features (features.py).
3. Hold out two whole business domains for an honest test.
4. Train a gradient-boosted tree classifier on the rest.
5. Pick the decision threshold on a validation split, report metrics,
   compare with a name-only baseline, then retrain on everything and save.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone

import numpy as np
import sklearn
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import average_precision_score, roc_auc_score

from .features import FEATURES, feature_matrix
from .generator import DOMAINS, generate
from .matcher import ARTIFACTS, CARD_PATH, MODEL_PATH, assign
from .treemodel import export
from .profiling import profile_table

HELD_OUT = ["logistics", "support"]


def build(pairs):
    items = []
    for tp in pairs:
        sp, tp_ = profile_table(tp.source), profile_table(tp.target)
        X = feature_matrix(sp, tp_)
        y = np.zeros((len(sp), len(tp_)), dtype=np.int8)
        tidx = {c.name: j for j, c in enumerate(tp_)}
        for i, c in enumerate(sp):
            if c.name in tp.truth:
                y[i, tidx[tp.truth[c.name]]] = 1
        items.append((X, y, tp))
    return items


def flat(items):
    X = np.concatenate([x.reshape(-1, x.shape[-1]) for x, _, _ in items])
    y = np.concatenate([y.reshape(-1) for _, y, _ in items])
    return X, y


def new_model():
    return HistGradientBoostingClassifier(
        max_iter=300, learning_rate=0.08, max_leaf_nodes=31, min_samples_leaf=30,
        l2_regularization=1.0, class_weight="balanced", random_state=0,
    )


def assignment_metrics(items, scorer, threshold):
    tp = fp = fn = 0
    top1_hit = top1_total = 0
    for X, y, _ in items:
        p = scorer(X)
        chosen = assign(p, threshold)
        truth = {i: int(np.argmax(y[i])) for i in range(y.shape[0]) if y[i].any()}
        for i, j in chosen.items():
            if truth.get(i) == j:
                tp += 1
            else:
                fp += 1
        fn += sum(1 for i, j in truth.items() if chosen.get(i) != j)
        for i, j in truth.items():
            top1_total += 1
            top1_hit += int(np.argmax(p[i]) == j)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"precision": round(precision, 4), "recall": round(recall, 4), "f1": round(f1, 4),
            "top1_accuracy": round(top1_hit / max(top1_total, 1), 4)}


def name_only_scorer(X):
    i_ts = FEATURES.index("name_token_set")
    i_cj = FEATURES.index("concept_jaccard")
    return 0.6 * X[:, :, i_ts] + 0.4 * X[:, :, i_cj]


def main(n_per_domain: int = 45):
    t0 = time.time()
    train_domains = [d for d in DOMAINS if d not in HELD_OUT]
    print("generating data…")
    train_pairs = generate(n_per_domain, seed=7, domains=train_domains)
    test_pairs = generate(n_per_domain // 2, seed=99, domains=HELD_OUT)
    train_items, test_items = build(train_pairs), build(test_pairs)

    # validation split (by table pair) for choosing the threshold
    cut = int(len(train_items) * 0.8)
    rng = np.random.default_rng(0)
    order = rng.permutation(len(train_items))
    fit_items = [train_items[k] for k in order[:cut]]
    val_items = [train_items[k] for k in order[cut:]]

    Xf, yf = flat(fit_items)
    print(f"fitting on {len(yf):,} pairs ({int(yf.sum()):,} positives)…")
    clf = new_model().fit(Xf, yf)

    def scorer(X):
        return clf.predict_proba(X.reshape(-1, X.shape[-1]))[:, 1].reshape(X.shape[:2])

    best_t, best_f1 = 0.5, -1
    for t in np.arange(0.3, 0.9, 0.05):
        f1 = assignment_metrics(val_items, scorer, float(t))["f1"]
        if f1 > best_f1:
            best_t, best_f1 = float(round(t, 2)), f1
    print("threshold", best_t, "val f1", best_f1)

    Xt, yt = flat(test_items)
    pt = clf.predict_proba(Xt)[:, 1]
    test = assignment_metrics(test_items, scorer, best_t)
    test["roc_auc"] = round(float(roc_auc_score(yt, pt)), 4)
    test["avg_precision"] = round(float(average_precision_score(yt, pt)), 4)

    base_best = max(
        (assignment_metrics(val_items, name_only_scorer, float(t)) | {"t": float(round(t, 2))} for t in np.arange(0.3, 0.9, 0.05)),
        key=lambda m: m["f1"],
    )
    baseline = assignment_metrics(test_items, name_only_scorer, base_best["t"])
    print("held-out test:", test)
    print("name-only baseline:", baseline)

    # final model: train on all domains (train + held-out), same settings
    all_items = train_items + test_items
    Xa, ya = flat(all_items)
    final = new_model().fit(Xa, ya)

    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    version = "sb-match-v1." + datetime.now(timezone.utc).strftime("%Y%m%d")
    export(final, MODEL_PATH, version=version, threshold=best_t, features=",".join(FEATURES))

    card = {
        "name": "SchemaBridge column matcher",
        "version": version,
        "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "algorithm": "Gradient-boosted decision trees (scikit-learn HistGradientBoostingClassifier) scoring every source/target column pair, followed by one-to-one Hungarian assignment",
        "features": FEATURES,
        "n_features": len(FEATURES),
        "training_data": {
            "source": "Synthetic legacy/modern table pairs generated with Faker",
            "domains": list(DOMAINS),
            "table_pairs": len(all_items),
            "column_pairs": int(len(ya)),
            "positive_pairs": int(ya.sum()),
        },
        "evaluation": {
            "protocol": f"Trained without the {', '.join(HELD_OUT)} domains, tested only on them (unseen domains)",
            "threshold": best_t,
            "model": test,
            "baseline_name_only": baseline,
        },
        "thresholds": {"auto_accept_suggestion": 0.85, "minimum_match": best_t},
        "limitations": [
            "Trained on synthetic data; real legacy systems can contain naming habits the generator does not produce.",
            "The held-out test domains are unseen, but they share many column concepts (ids, dates, contact fields) with training domains, so real-world accuracy will be lower than the test score.",
            "Works on one source table and one target table at a time.",
            "Value-based evidence needs at least a few dozen rows per column.",
            "Category code mappings (e.g. 1 -> 'new') are inferred from frequency order and must be reviewed.",
        ],
        "library_versions": {"scikit-learn (training)": sklearn.__version__, "numpy (training + serving)": np.__version__},
        "serving": "trees exported to numpy arrays; the web app needs no scikit-learn or scipy",
        "train_seconds": round(time.time() - t0, 1),
    }
    CARD_PATH.write_text(json.dumps(card, indent=2))
    print("saved", MODEL_PATH, "in", card["train_seconds"], "s")


if __name__ == "__main__":
    main()
