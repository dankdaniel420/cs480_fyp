from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pytest
from forecaster.bundle import load_bundle
from forecasting import (
    CRITICAL_RULES,
    REQUIRED_METRICS,
    add_causal_features,
    add_threshold_labels,
    positive_probability,
    score_frame,
)
from sklearn.dummy import DummyClassifier

REPO_ROOT = Path(__file__).resolve().parents[3]


def make_host_df(hosts=("h1", "h2")):
    times = pd.date_range("2026-08-01 00:00:00", periods=5, freq="15min", tz="UTC")
    rows = []
    for host in hosts:
        for i, time in enumerate(times):
            row = {"_time": time, "host": host}
            for metric in REQUIRED_METRICS:
                row[metric] = float(i)
            rows.append(row)
    return pd.DataFrame(rows)


def make_context(host_df):
    hosts = {}
    for host in host_df["host"].unique():
        hosts[host] = {"provisioned_iops": 100.0, "cpu_cores": 8, "queue_baseline": 0.1}
    return {"hosts": hosts, "global": {"provisioned_iops": 100.0, "queue_baseline": 0.1}}


def make_bundle(host_df):
    context = make_context(host_df)
    labelled = add_threshold_labels(host_df, context, set())
    _, feature_cols = add_causal_features(labelled, [], set())

    dummy_x = np.zeros((10, 1))
    dummy_y = np.array([0] * 9 + [1])
    model = DummyClassifier(strategy="prior").fit(dummy_x, dummy_y)

    return {
        "critical_rules": CRITICAL_RULES,
        "feature_cols": feature_cols,
        "normalizer": {"feature_cols": feature_cols, "mode": "none"},
        "forecast_horizons": {15: 1},
        "models": {15: {rule: model for rule in CRITICAL_RULES}},
        "overall_models": {},
        "overall_thresholds": {15: 0.5},
        "metric_thresholds": {15: {rule: 0.5 for rule in CRITICAL_RULES}},
        "threshold_context": context,
        "training_config": {"excluded_metrics": [], "feature_options": []},
    }


def test_positive_probability_handles_single_class():
    model = DummyClassifier(strategy="prior").fit(np.zeros((5, 1)), np.zeros(5))
    probabilities = positive_probability(model, np.zeros((3, 1)))
    assert list(probabilities) == [0.0, 0.0, 0.0]


def test_score_frame_produces_expected_columns():
    host_df = make_host_df()
    bundle = make_bundle(host_df)
    scored = score_frame(bundle, host_df)

    assert "critical_probability_15m" in scored.columns
    assert "predicted_critical_within_15m" in scored.columns
    assert "predicted_reasons_15m" in scored.columns
    assert set(scored["host"].unique()) == {"h1", "h2"}
    assert len(scored) == 10


def test_score_frame_raises_on_missing_feature():
    host_df = make_host_df()
    bundle = make_bundle(host_df)
    bundle["feature_cols"] = bundle["feature_cols"] + ["not_a_real_feature"]
    with pytest.raises(ValueError):
        score_frame(bundle, host_df)


def test_score_frame_scores_a_host_the_bundle_never_saw():
    # The bundle's global context has no cpu_cores, as in bundles trained before
    # fit_threshold_context stored one; this used to raise KeyError: 'cpu_cores'.
    bundle = make_bundle(make_host_df(("h1",)))
    scored = score_frame(bundle, make_host_df(("never_seen",)))
    assert set(scored["host"]) == {"never_seen"}
    assert len(scored) == 5


def test_load_bundle_rejects_missing_keys(tmp_path):
    bad = tmp_path / "bad.joblib"
    joblib.dump({"models": {}}, bad)
    with pytest.raises(ValueError):
        load_bundle(bad)


@pytest.mark.skipif(
    not (REPO_ROOT / "ml" / "hist" / "critical_state_forecaster.joblib").is_file(),
    reason="trained bundle not available",
)
def test_score_frame_smoke_with_real_bundle():
    bundle = load_bundle(REPO_ROOT / "ml" / "hist" / "critical_state_forecaster.joblib")
    hosts = tuple(list(bundle["threshold_context"]["hosts"])[:2])
    host_df = make_host_df(hosts)
    scored = score_frame(bundle, host_df)
    assert "predicted_critical_within_60m" in scored.columns
