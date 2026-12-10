"""Calibration metrics, Platt/binned calibrators, abstain threshold, bootstrap CIs (numpy only)."""
from __future__ import annotations

import hashlib
import json

import numpy as np

FEATURES = ["model_conf", "evidence_score", "citation_rate"]


class LeakageError(ValueError):
    """Calibrator fitting was asked to use incidents from the held-out test split."""


def _idx(conf, n_bins: int):
    return np.minimum((np.clip(np.asarray(conf, float), 0, 1) * n_bins).astype(int), n_bins - 1)


def reliability_table(conf, correct, n_bins: int = 5) -> list[dict]:
    c = np.clip(np.asarray(conf, float), 0, 1)
    y = np.asarray(correct, float)
    idx = _idx(c, n_bins)
    rows = []
    for b in range(n_bins):
        m = idx == b
        n = int(m.sum())
        rows.append({"lo": b / n_bins, "hi": (b + 1) / n_bins, "count": n,
                     "mean_conf": float(c[m].mean()) if n else None,
                     "accuracy": float(y[m].mean()) if n else None})
    return rows


def ece(conf, correct, n_bins: int = 5) -> float:
    n = len(conf)
    if n == 0:
        return 0.0
    return float(sum(r["count"] / n * abs(r["accuracy"] - r["mean_conf"])
                     for r in reliability_table(conf, correct, n_bins) if r["count"]))


def brier(conf, correct) -> float:
    c, y = np.asarray(conf, float), np.asarray(correct, float)
    return float(np.mean((c - y) ** 2)) if len(c) else 0.0


def accuracy(_conf, correct) -> float:
    return float(np.mean(np.asarray(correct, float))) if len(correct) else 0.0


def bootstrap_ci(metric, conf, correct, n_boot: int = 1000, seed: int = 7) -> list[float]:
    c, y = np.asarray(conf, float), np.asarray(correct, float)
    if len(c) == 0:
        return [0.0, 0.0]
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(c), size=(n_boot, len(c)))
    stats = [metric(c[i], y[i]) for i in idx]
    lo, hi = np.percentile(stats, [2.5, 97.5])
    return [float(lo), float(hi)]


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 1.0
    p = k / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return float(max(0.0, centre - half)), float(min(1.0, centre + half))


def calibration_block(conf, correct, ids, seed: int = 7, n_bins: int = 5) -> dict:
    bins = reliability_table(conf, correct, n_bins)
    for b in bins:
        lo, hi = wilson(int(round((b["accuracy"] or 0) * b["count"])), b["count"])
        b["ci_lo"], b["ci_hi"] = (lo, hi) if b["count"] else (None, None)
    return {
        "n": len(conf), "bins": bins,
        "ece": ece(conf, correct, n_bins), "ece_ci": bootstrap_ci(ece, conf, correct, seed=seed),
        "brier": brier(conf, correct), "brier_ci": bootstrap_ci(brier, conf, correct, seed=seed),
        "points": [{"incident_id": i, "conf": round(float(c), 6), "correct": int(y)}
                   for i, c, y in zip(ids, conf, correct)],
    }


def _sigmoid(z):
    return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))


def fit_platt(X, y, l2: float = 0.05, lr: float = 0.5, iters: int = 3000):
    X, y = np.asarray(X, float), np.asarray(y, float)
    w = np.zeros(X.shape[1])
    p0 = float(np.clip(y.mean(), 0.05, 0.95))
    b = float(np.log(p0 / (1 - p0)))
    for _ in range(iters):
        p = _sigmoid(X @ w + b)
        w -= lr * (X.T @ (p - y) / len(y) + l2 * w)
        b -= lr * float(np.mean(p - y))
    return w, b


def log_loss(p, y) -> float:
    p = np.clip(np.asarray(p, float), 1e-9, 1 - 1e-9)
    y = np.asarray(y, float)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def _pav(vals, wts):
    blocks: list[list[float]] = []
    for v, w in zip(vals, wts):
        blocks.append([v, w, 1])
        while len(blocks) > 1 and blocks[-2][0] > blocks[-1][0]:
            v2, w2, n2 = blocks.pop()
            v1, w1, n1 = blocks.pop()
            w = w1 + w2
            blocks.append([(v1 * w1 + v2 * w2) / w if w else (v1 + v2) / 2, w, n1 + n2])
    out: list[float] = []
    for v, _, n in blocks:
        out += [v] * int(n)
    return out


def fit_binned(conf, y, n_bins: int = 5) -> list[float]:
    tab = reliability_table(conf, y, n_bins)
    vals = [t["accuracy"] if t["count"] else (t["lo"] + t["hi"]) / 2 for t in tab]
    return [float(v) for v in _pav(vals, [t["count"] for t in tab])]


def choose_threshold(conf, correct, min_coverage: float = 0.6) -> tuple[float, str]:
    c, y = np.asarray(conf, float), np.asarray(correct, float)
    if len(c) == 0:
        return 0.0, "no data"
    best = None
    for t in sorted(set(c.tolist())):
        m = c >= t
        if m.mean() >= min_coverage:
            prec = float(y[m].mean())
            if best is None or prec > best[1] + 1e-12:
                best = (t, prec)
    if best is not None:
        return float(best[0]), f"max precision subject to coverage >= {min_coverage:.0%}"
    best_f = (0.0, -1.0)
    for t in sorted(set(c.tolist())):
        m = c >= t
        tp = float(y[m].sum())
        prec, rec = tp / max(m.sum(), 1), tp / max(y.sum(), 1)
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        if f1 > best_f[1]:
            best_f = (float(t), f1)
    return best_f[0], "max F1 (coverage target unreachable)"


def fit_calibrator(X, y, incident_ids, test_ids, min_coverage: float = 0.6) -> dict:
    leaked = set(incident_ids) & set(test_ids)
    if leaked:
        raise LeakageError(f"calibrator fit received test-split incidents: {sorted(leaked)[:3]}")
    X, y = np.asarray(X, float), np.asarray(y, float)
    digest = hashlib.sha256(json.dumps([np.round(X, 6).tolist(), y.tolist(), list(incident_ids)]).encode()).hexdigest()
    if len(y) >= 5 and 0 < y.sum() < len(y):
        w, b = fit_platt(X, y)
        art = {"kind": "platt", "features": FEATURES, "weights": [float(v) for v in w], "bias": float(b)}
    else:
        art = {"kind": "binned", "features": ["model_conf"], "values": fit_binned(X[:, 0], y)}
    final = np.array([apply_calibrator(art, row) for row in X])
    t, objective = choose_threshold(final, y, min_coverage)
    art.update(threshold=t, objective=objective, fit_data_hash=digest, fit_incident_ids=sorted(set(incident_ids)),
               n_fit=int(len(y)))
    return art


def apply_calibrator(art: dict, features) -> float:
    f = np.asarray(features, float)
    if art["kind"] == "platt":
        return float(_sigmoid(f @ np.asarray(art["weights"]) + art["bias"]))
    vals = art["values"]
    return float(vals[int(_idx([f[0]], len(vals))[0])])
