"""Load a trained forecaster bundle.

The labelling, feature and scoring pipeline is not copied here: the service
imports it from ``ml/hist-grad-classifier/forecasting.py`` (the Dockerfile ships
that file as the top-level ``forecasting`` module), so inference can't drift
from the code the bundle was trained with.
"""

from __future__ import annotations

import joblib


def load_bundle(path) -> dict:
    """Load and sanity-check a trained critical_state_forecaster bundle."""
    bundle = joblib.load(path)
    required = {
        "models",
        "feature_cols",
        "overall_thresholds",
        "metric_thresholds",
        "threshold_context",
        "normalizer",
        "forecast_horizons",
        "critical_rules",
    }
    missing = sorted(required - set(bundle))
    if missing:
        raise ValueError(f"Bundle at {path} is missing required keys: {missing}")
    return bundle
