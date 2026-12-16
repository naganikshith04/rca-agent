import json
from pathlib import Path

import numpy as np
import pytest

from rca.calibration import (LeakageError, apply_calibrator, bootstrap_ci, brier, choose_threshold, ece, fit_binned,
                             fit_calibrator, fit_platt, log_loss, reliability_table)
from rca.data.load import load_split

FIX = Path(__file__).resolve().parents[1] / "web" / "fixtures" / "rebucket.json"  # shared with the web tests


def test_ece_hand_values():
    assert ece([0.1] * 10, [1] + [0] * 9) == pytest.approx(0.0)
    assert ece([0.9] * 10, [1] * 5 + [0] * 5) == pytest.approx(0.4)
    assert ece([], []) == 0.0


def test_brier_hand_value():
    assert brier([1.0, 0.0, 0.5], [1, 1, 0]) == pytest.approx((0 + 1 + 0.25) / 3)


def test_reliability_bins_counts():
    t = reliability_table([0.0, 0.19, 0.2, 1.0], [0, 1, 1, 1])
    assert [b["count"] for b in t] == [2, 1, 0, 0, 1]
    assert t[0]["accuracy"] == 0.5 and t[2]["accuracy"] is None


def test_bootstrap_is_deterministic_and_brackets():
    rng = np.random.default_rng(1)
    conf = rng.uniform(size=100)
    y = (rng.uniform(size=100) < conf).astype(int)
    a = bootstrap_ci(brier, conf, y, seed=7)
    assert a == bootstrap_ci(brier, conf, y, seed=7)
    assert a != bootstrap_ci(brier, conf, y, seed=8)
    assert a[0] <= brier(conf, y) <= a[1]


def _synthetic(n=300):
    rng = np.random.default_rng(3)
    ev = rng.uniform(size=n)
    X = np.column_stack([rng.uniform(size=n), ev, rng.uniform(size=n)])
    y = (rng.uniform(size=n) < ev).astype(float)
    return X, y


def test_platt_learns_predictive_feature():
    X, y = _synthetic()
    w, b = fit_platt(X, y)
    assert w[1] > 0 and w[1] > abs(w[0]) and w[1] > abs(w[2])
    art = {"kind": "platt", "weights": list(w), "bias": b}
    p = [apply_calibrator(art, r) for r in X]
    assert log_loss(p, y) < log_loss([y.mean()] * len(y), y)
    assert (w, b)[0].tolist() == fit_platt(X, y)[0].tolist()  # deterministic


def test_binned_is_monotone():
    vals = fit_binned([0.1, 0.1, 0.5, 0.5, 0.9, 0.9], [1, 1, 0, 0, 0, 1])
    assert vals == sorted(vals)


def test_threshold_prefers_precision_with_coverage():
    conf = [0.2, 0.3, 0.6, 0.7, 0.8, 0.9, 0.95, 0.99, 0.5, 0.4]
    y = [0, 0, 1, 0, 1, 1, 1, 1, 0, 0]
    t, why = choose_threshold(conf, y, 0.6)
    kept = [c >= t for c in conf]
    assert sum(kept) / len(conf) >= 0.6 and "precision" in why


def test_fit_is_deterministic_and_rejects_test_ids(repo_settings):
    X, y = _synthetic(40)
    dev_ids = [f"d{i}" for i in range(40)]
    test_ids = load_split(repo_settings)["test"]
    a = fit_calibrator(X, y, dev_ids, test_ids)
    assert a == fit_calibrator(X, y, dev_ids, test_ids)
    assert a["kind"] == "platt" and a["fit_data_hash"] and 0 <= a["threshold"] <= 1
    with pytest.raises(LeakageError):
        fit_calibrator(X, y, dev_ids[:-1] + [test_ids[0]], test_ids)


def test_single_class_falls_back_to_binned():
    X = np.array([[0.9, 0.5, 1.0]] * 6)
    assert fit_calibrator(X, [1] * 6, list("abcdef"), [])["kind"] == "binned"


def test_rebucket_fixture_matches_python_binning():
    fx = json.loads(FIX.read_text())
    for case in fx["cases"]:
        kept = [p for p in fx["points"] if p["conf"] >= case["threshold"]]
        conf, y = [p["conf"] for p in kept], [p["correct"] for p in kept]
        assert len(kept) == case["expected"]["n"]
        assert [b["count"] for b in reliability_table(conf, y)] == case["expected"]["counts"]
        assert ece(conf, y) == pytest.approx(case["expected"]["ece"], abs=1e-6)
