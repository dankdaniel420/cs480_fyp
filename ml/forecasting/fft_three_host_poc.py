"""Three-host implementation of the FFT/Fourier failure-prediction HLD.

The module intentionally depends only on NumPy and Pandas so the accompanying
notebook runs in the project's existing environment without scikit-learn.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd

SELECTED_HOSTS = (
    "8924.zur.domain.net",  # 31 GB, low failure prevalence
    "1853.tky.domain.net",  # 15 GB, moderate failure prevalence
    "3837.ldn.domain.net",  # 15 GB, high failure prevalence
)

STAGE_A_METRICS = ("Avg_CPU", "Avg Queue", "Req/S", "Write/S")
CADENCE = pd.Timedelta(minutes=15)

CPU_WARNING_PCT = 80.0
CPU_CRITICAL_PCT = 90.0
MEMORY_WARNING_PCT = 80.0
MEMORY_CRITICAL_PCT = 90.0
QUEUE_WINDOW = 7 * 24 * 4
QUEUE_MIN_PERIODS = 96
QUEUE_WARNING_SIGMAS = 3.0
QUEUE_WARNING_MIN_DELTA = 0.5
SUSTAINED_INTERVALS = 3
PREDICTION_HORIZON = 4
STAGE_A_WINDOW_WEEKS = 4
STAGE_A_REFIT_WEEKS = 1


def _sigmoid(values: np.ndarray) -> np.ndarray:
    values = np.clip(values, -35.0, 35.0)
    return 1.0 / (1.0 + np.exp(-values))


@dataclass
class RidgeRegressor:
    """Small standardized ridge regressor with median imputation."""

    alpha: float = 8.0

    def fit(self, features: pd.DataFrame, target: pd.Series) -> "RidgeRegressor":
        self.columns_ = list(features.columns)
        clean = features.replace([np.inf, -np.inf], np.nan).astype(float)
        self.medians_ = clean.median().fillna(0.0)
        clean = clean.fillna(self.medians_)
        self.means_ = clean.mean()
        self.scales_ = clean.std(ddof=0).replace(0, 1.0).fillna(1.0)
        matrix = ((clean - self.means_) / self.scales_).to_numpy()
        design = np.column_stack([np.ones(len(matrix)), matrix])
        penalty = np.eye(design.shape[1]) * self.alpha
        penalty[0, 0] = 0.0
        self.coef_ = np.linalg.solve(design.T @ design + penalty, design.T @ target.to_numpy(float))
        return self

    def predict(self, features: pd.DataFrame) -> np.ndarray:
        clean = features.reindex(columns=self.columns_).replace([np.inf, -np.inf], np.nan).astype(float)
        clean = clean.fillna(self.medians_)
        matrix = ((clean - self.means_) / self.scales_).to_numpy()
        return np.column_stack([np.ones(len(matrix)), matrix]) @ self.coef_


@dataclass
class LogisticRegressor:
    """Class-balanced L2 logistic regression trained with gradient descent."""

    alpha: float = 1.0
    learning_rate: float = 0.08
    iterations: int = 900

    def fit(self, features: pd.DataFrame, target: pd.Series) -> "LogisticRegressor":
        self.columns_ = list(features.columns)
        clean = features.replace([np.inf, -np.inf], np.nan).astype(float)
        self.medians_ = clean.median().fillna(0.0)
        clean = clean.fillna(self.medians_)
        self.means_ = clean.mean()
        self.scales_ = clean.std(ddof=0).replace(0, 1.0).fillna(1.0)
        matrix = ((clean - self.means_) / self.scales_).to_numpy()
        design = np.column_stack([np.ones(len(matrix)), matrix])
        labels = target.to_numpy(float)

        positives = max(labels.sum(), 1.0)
        negatives = max(len(labels) - labels.sum(), 1.0)
        weights = np.where(labels == 1, len(labels) / (2 * positives), len(labels) / (2 * negatives))
        weights = weights / weights.mean()

        coef = np.zeros(design.shape[1])
        for step in range(self.iterations):
            probability = _sigmoid(design @ coef)
            gradient = design.T @ ((probability - labels) * weights) / len(labels)
            regularization = self.alpha * coef / len(labels)
            regularization[0] = 0.0
            rate = self.learning_rate / np.sqrt(1.0 + step / 200.0)
            coef -= rate * (gradient + regularization)
        self.coef_ = coef
        return self

    def predict_proba(self, features: pd.DataFrame) -> np.ndarray:
        clean = features.reindex(columns=self.columns_).replace([np.inf, -np.inf], np.nan).astype(float)
        clean = clean.fillna(self.medians_)
        matrix = ((clean - self.means_) / self.scales_).to_numpy()
        design = np.column_stack([np.ones(len(matrix)), matrix])
        return _sigmoid(design @ self.coef_)

    def coefficient_table(self) -> pd.DataFrame:
        return (
            pd.DataFrame({"feature": self.columns_, "coefficient": self.coef_[1:]})
            .assign(abs_coefficient=lambda frame: frame["coefficient"].abs())
            .sort_values("abs_coefficient", ascending=False)
            .reset_index(drop=True)
        )


def load_selected_hosts(csv_path: str | Path, hosts: Iterable[str] = SELECTED_HOSTS) -> pd.DataFrame:
    """Read the wide CSV and reshape only the selected hosts."""
    raw = pd.read_csv(csv_path, low_memory=False)
    raw["_time"] = pd.to_datetime(raw["_time"], utc=True)
    parsed = []
    for column in raw.columns:
        if column == "_time" or ": " not in column:
            continue
        metric, host = column.split(": ", 1)
        parsed.append((column, metric, host))

    available_hosts = {host for _, _, host in parsed}
    requested_hosts = tuple(hosts)
    missing_hosts = set(requested_hosts) - available_hosts
    if missing_hosts:
        raise ValueError(f"Hosts not found in CSV: {sorted(missing_hosts)}")

    frames = []
    for host in requested_hosts:
        host_columns = {metric: column for column, metric, column_host in parsed if column_host == host}
        frame = pd.DataFrame({"_time": raw["_time"]})
        frame["host"] = host
        frame["site"] = host.split(".")[1]
        for metric, column in host_columns.items():
            frame[metric] = pd.to_numeric(raw[column], errors="coerce")
        frames.append(frame)

    return pd.concat(frames, ignore_index=True).sort_values(["host", "_time"]).reset_index(drop=True)


def classify_coverage(frame: pd.DataFrame) -> pd.DataFrame:
    result = frame.copy()
    metric_columns = [c for c in result.columns if c not in {"_time", "host", "site"}]
    any_present = result[metric_columns].notna().any(axis=1)
    observed = result.loc[any_present]
    first = observed.groupby("host")["_time"].min()
    last = observed.groupby("host")["_time"].max()
    result["first_observed"] = result["host"].map(first)
    result["last_observed"] = result["host"].map(last)
    result["outside_host_coverage"] = result["_time"].lt(result["first_observed"]) | result["_time"].gt(result["last_observed"])
    result["missing_metric_count"] = result[metric_columns].isna().sum(axis=1)
    result["fully_blank"] = result[metric_columns].isna().all(axis=1)
    result["partial_blank"] = result[metric_columns].isna().any(axis=1) & ~result["fully_blank"]
    return result


def add_threshold_labels(frame: pd.DataFrame) -> pd.DataFrame:
    """Apply the same configurable threshold assumptions as the EDA."""
    result = frame.copy().sort_values(["host", "_time"])
    result["memory_used_pct"] = 100 * result["memUsedGB"] / result["memTotalGB"].where(result["memTotalGB"].gt(0))

    queue_group = result.groupby("host", sort=False)["Avg Queue"]
    result["queue_baseline"] = queue_group.transform(
        lambda series: series.shift(1).rolling(QUEUE_WINDOW, min_periods=QUEUE_MIN_PERIODS).median()
    )
    absolute_deviation = (result["Avg Queue"] - result["queue_baseline"]).abs()
    result["queue_mad"] = absolute_deviation.groupby(result["host"], sort=False).transform(
        lambda series: series.shift(1).rolling(QUEUE_WINDOW, min_periods=QUEUE_MIN_PERIODS).median()
    )
    result["queue_warning_threshold"] = result["queue_baseline"] + np.maximum(
        QUEUE_WARNING_SIGMAS * 1.4826 * result["queue_mad"], QUEUE_WARNING_MIN_DELTA
    )
    queue_warning = result["Avg Queue"].gt(result["queue_warning_threshold"])
    queue_run = queue_warning.groupby(result["host"], sort=False).transform(
        lambda series: series.rolling(SUSTAINED_INTERVALS, min_periods=SUSTAINED_INTERVALS).sum()
    )

    swap_delta = result.groupby("host", sort=False)["pgSwapOutGB"].diff()
    result["swap_out_delta"] = swap_delta.where(swap_delta.ge(0))
    swap_warning = result["swap_out_delta"].gt(0)
    swap_run = swap_warning.groupby(result["host"], sort=False).transform(
        lambda series: series.rolling(SUSTAINED_INTERVALS, min_periods=SUSTAINED_INTERVALS).sum()
    )

    result["cpu_warning"] = result["Avg_CPU"].gt(CPU_WARNING_PCT)
    result["cpu_critical"] = result["Avg_CPU"].gt(CPU_CRITICAL_PCT)
    result["memory_warning"] = result["memory_used_pct"].gt(MEMORY_WARNING_PCT)
    result["memory_critical"] = result["memory_used_pct"].gt(MEMORY_CRITICAL_PCT)
    result["queue_warning"] = queue_warning
    result["queue_critical"] = queue_warning & queue_run.ge(SUSTAINED_INTERVALS)
    result["swap_warning"] = swap_warning
    result["swap_critical"] = swap_warning & swap_run.ge(SUSTAINED_INTERVALS)

    warning = result[["cpu_warning", "memory_warning", "queue_warning", "swap_warning"]].any(axis=1)
    critical = result[["cpu_critical", "memory_critical", "queue_critical", "swap_critical"]].any(axis=1)
    result["severity"] = np.select(
        [result["outside_host_coverage"], critical, warning],
        ["outside_coverage", "critical", "warning"],
        default="normal",
    )
    result["is_failure"] = result["severity"].isin(["warning", "critical"])
    return result


def assign_time_partitions(frame: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, pd.Timestamp]]:
    """Create a 45/15/20/20 chronological split.

    The first block supplies FFT discovery and initial Stage A history. Rolling
    Stage A models use only the four weeks preceding each prediction block, so
    Stage B sees genuinely out-of-time residuals in every modelling partition.
    """
    result = frame.copy()
    times = np.array(sorted(result.loc[~result["outside_host_coverage"], "_time"].unique()))
    cut_a, cut_b, cut_c = (times[int(len(times) * fraction)] for fraction in (0.45, 0.60, 0.80))
    result["partition"] = np.select(
        [result["_time"].lt(cut_a), result["_time"].lt(cut_b), result["_time"].lt(cut_c)],
        ["stage_a_train", "stage_b_train", "validation"],
        default="test",
    )
    result.loc[result["outside_host_coverage"], "partition"] = "outside_coverage"
    return result, {"stage_a_end": cut_a, "stage_b_end": cut_b, "validation_end": cut_c}


def fourier_features(timestamps: pd.Series, prefix: str = "") -> pd.DataFrame:
    elapsed_days = timestamps.astype("int64").to_numpy() / 1e9 / 86_400
    values: dict[str, np.ndarray] = {}
    for harmonic in (1, 2, 3):
        angle = 2 * np.pi * harmonic * elapsed_days
        values[f"{prefix}daily_sin_{harmonic}"] = np.sin(angle)
        values[f"{prefix}daily_cos_{harmonic}"] = np.cos(angle)
    for harmonic in (1, 2):
        angle = 2 * np.pi * harmonic * elapsed_days / 7
        values[f"{prefix}weekly_sin_{harmonic}"] = np.sin(angle)
        values[f"{prefix}weekly_cos_{harmonic}"] = np.cos(angle)
    return pd.DataFrame(values, index=timestamps.index)


def _rolling_mad(series: pd.Series, window: int, min_periods: int) -> pd.Series:
    shifted = series.shift(1)
    median = shifted.rolling(window, min_periods=min_periods).median()
    return (shifted - median).abs().rolling(window, min_periods=min_periods).median()


def stage_a_features(
    host_frame: pd.DataFrame,
    metric: str,
    fourier_mode: str = "daily_weekly",
) -> pd.DataFrame:
    if fourier_mode not in {"none", "daily", "daily_weekly"}:
        raise ValueError(f"Unknown Fourier mode: {fourier_mode}")
    all_fourier = fourier_features(host_frame["_time"])
    if fourier_mode == "none":
        features = pd.DataFrame(index=host_frame.index)
    elif fourier_mode == "daily":
        features = all_fourier[[column for column in all_fourier if column.startswith("daily_")]].copy()
    else:
        features = all_fourier.copy()
    series = host_frame[metric]
    for lag in (1, 4, 96, 672):
        features[f"{metric}_lag_{lag}"] = series.shift(lag)
    for window, minimum in ((4, 2), (24, 8), (96, 24), (672, 96)):
        shifted = series.shift(1)
        features[f"{metric}_median_{window}"] = shifted.rolling(window, min_periods=minimum).median()
        features[f"{metric}_mad_{window}"] = _rolling_mad(series, window, minimum)
    if metric in {"Avg_CPU", "Avg Queue"}:
        features["current_req_s"] = host_frame["Req/S"]
        features["current_write_s"] = host_frame["Write/S"]
    return features


def _clip_metric_prediction(values: np.ndarray, metric: str) -> np.ndarray:
    upper_limit = 100.0 if metric == "Avg_CPU" else None
    return np.clip(values, 0.0, upper_limit)


def _prediction_bounds(
    training_actual: np.ndarray,
    training_prediction: np.ndarray,
    scored_prediction: np.ndarray,
    metric: str,
) -> tuple[np.ndarray, np.ndarray]:
    residual = training_actual - training_prediction
    lower_offset, upper_offset = np.nanquantile(residual, [0.05, 0.95])
    upper_limit = 100.0 if metric == "Avg_CPU" else None
    lower = np.clip(scored_prediction + lower_offset, 0.0, upper_limit)
    upper = np.clip(scored_prediction + upper_offset, 0.0, upper_limit)
    return lower, upper


def fit_stage_a_rolling(
    frame: pd.DataFrame,
    window_weeks: int = STAGE_A_WINDOW_WEEKS,
    refit_weeks: int = STAGE_A_REFIT_WEEKS,
) -> tuple[pd.DataFrame, dict[tuple[str, str], list[dict[str, object]]]]:
    """Generate Stage A predictions from a fixed-length sliding history.

    A fresh model is fitted at each weekly boundary using only the preceding
    four weeks. It then scores the following week. This adapts to changes in a
    host's baseline without allowing the prediction block into its own fit.
    """
    result = frame.copy()
    result["stage_a_train_start"] = pd.Series(pd.NaT, index=result.index, dtype="datetime64[ns, UTC]")
    result["stage_a_fit_time"] = pd.Series(pd.NaT, index=result.index, dtype="datetime64[ns, UTC]")
    models: dict[tuple[str, str], list[dict[str, object]]] = {}
    window = pd.Timedelta(weeks=window_weeks)
    refit_interval = pd.Timedelta(weeks=refit_weeks)

    for host, host_index in result.groupby("host", sort=False).groups.items():
        host_frame = result.loc[host_index].sort_values("_time")
        coverage = host_frame.loc[~host_frame["outside_host_coverage"]]
        first_prediction_time = coverage["_time"].min() + window
        last_time = coverage["_time"].max()

        for metric in STAGE_A_METRICS:
            features = stage_a_features(host_frame, metric)
            key = metric.replace(" ", "_").lower()
            for suffix in ("expected", "lower", "upper", "residual", "residual_z"):
                result.loc[host_frame.index, f"{key}_{suffix}"] = np.nan
            models[(host, metric)] = []

            prediction_start = first_prediction_time
            while prediction_start <= last_time:
                prediction_end = prediction_start + refit_interval
                training_start = prediction_start - window
                fit_mask = (
                    host_frame["_time"].ge(training_start)
                    & host_frame["_time"].lt(prediction_start)
                    & ~host_frame["outside_host_coverage"]
                    & ~host_frame["severity"].eq("critical")
                    & host_frame[metric].notna()
                )
                score_mask = (
                    host_frame["_time"].ge(prediction_start)
                    & host_frame["_time"].lt(prediction_end)
                    & ~host_frame["outside_host_coverage"]
                )
                if fit_mask.sum() < 7 * 24 * 4 or not score_mask.any():
                    prediction_start = prediction_end
                    continue

                model = RidgeRegressor().fit(features.loc[fit_mask], host_frame.loc[fit_mask, metric])
                training_prediction = model.predict(features.loc[fit_mask])
                upper_limit = 100.0 if metric == "Avg_CPU" else None
                training_prediction = np.clip(training_prediction, 0.0, upper_limit)
                training_residual = host_frame.loc[fit_mask, metric].to_numpy() - training_prediction
                center = float(np.nanmedian(training_residual))
                spread = float(1.4826 * np.nanmedian(np.abs(training_residual - center)))
                spread = max(spread, 1e-6)
                lower_offset, upper_offset = np.nanquantile(training_residual, [0.05, 0.95])
                scored_prediction = model.predict(features.loc[score_mask])
                scored_prediction = np.clip(scored_prediction, 0.0, upper_limit)
                scored_index = host_frame.index[score_mask]
                actual = host_frame.loc[score_mask, metric].to_numpy()

                lower_bound = np.clip(scored_prediction + lower_offset, 0.0, upper_limit)
                upper_bound = np.clip(scored_prediction + upper_offset, 0.0, upper_limit)

                result.loc[scored_index, f"{key}_expected"] = scored_prediction
                result.loc[scored_index, f"{key}_lower"] = lower_bound
                result.loc[scored_index, f"{key}_upper"] = upper_bound
                result.loc[scored_index, f"{key}_residual"] = actual - scored_prediction
                result.loc[scored_index, f"{key}_residual_z"] = (actual - scored_prediction - center) / spread
                result.loc[scored_index, "stage_a_train_start"] = training_start
                result.loc[scored_index, "stage_a_fit_time"] = prediction_start
                models[(host, metric)].append(
                    {
                        "training_start": training_start,
                        "training_end": prediction_start,
                        "prediction_end": min(prediction_end, last_time + CADENCE),
                        "model": model,
                        "residual_center": center,
                        "residual_spread": spread,
                    }
                )
                prediction_start = prediction_end
    return result, models


def run_stage_a_ablation(
    frame: pd.DataFrame,
    metric: str = "Avg_CPU",
    window_weeks: tuple[int, ...] = (4, 6, 8),
    refit_weeks: int = 1,
) -> pd.DataFrame:
    """Compare seasonal and Fourier feature sets on identical future blocks.

    Every candidate scores the common period available to the longest history
    window. The returned rows are weekly, allowing validation-only selection
    followed by a separate final-test report.
    """
    rows: list[dict[str, object]] = []
    maximum_window = pd.Timedelta(weeks=max(window_weeks))
    refit_interval = pd.Timedelta(weeks=refit_weeks)
    feature_sets = {
        "lags_rolling": "none",
        "daily_fourier": "daily",
        "daily_weekly_fourier": "daily_weekly",
    }

    for host, host_frame in frame.groupby("host", sort=False):
        host_frame = host_frame.sort_values("_time")
        coverage = host_frame.loc[~host_frame["outside_host_coverage"]]
        first_prediction_time = coverage["_time"].min() + maximum_window
        last_time = coverage["_time"].max()
        candidate_features = {
            name: stage_a_features(host_frame, metric, fourier_mode=mode) for name, mode in feature_sets.items()
        }

        prediction_start = first_prediction_time
        while prediction_start <= last_time:
            prediction_end = prediction_start + refit_interval
            common_score_mask = (
                host_frame["_time"].ge(prediction_start)
                & host_frame["_time"].lt(prediction_end)
                & ~host_frame["outside_host_coverage"]
                & host_frame[metric].notna()
                & host_frame["partition"].isin(["validation", "test"])
            )
            if not common_score_mask.any():
                prediction_start = prediction_end
                continue

            for history_weeks in window_weeks:
                training_start = prediction_start - pd.Timedelta(weeks=history_weeks)
                fit_mask = (
                    host_frame["_time"].ge(training_start)
                    & host_frame["_time"].lt(prediction_start)
                    & ~host_frame["outside_host_coverage"]
                    & ~host_frame["severity"].eq("critical")
                    & host_frame[metric].notna()
                )
                if fit_mask.sum() < 7 * 24 * 4:
                    continue

                training = host_frame.loc[fit_mask]
                scored = host_frame.loc[common_score_mask]
                training_hour = (
                    training["_time"].dt.dayofweek * 96 + training["_time"].dt.hour * 4 + training["_time"].dt.minute // 15
                )
                scored_hour = scored["_time"].dt.dayofweek * 96 + scored["_time"].dt.hour * 4 + scored["_time"].dt.minute // 15
                seasonal = training.assign(hour_of_week=training_hour).groupby("hour_of_week")[metric].median()
                fallback = training[metric].median()
                seasonal_training_prediction = training_hour.map(seasonal).fillna(fallback).to_numpy()
                seasonal_scored_prediction = scored_hour.map(seasonal).fillna(fallback).to_numpy()
                candidate_predictions: dict[str, tuple[np.ndarray, np.ndarray]] = {
                    "hour_of_week": (seasonal_training_prediction, seasonal_scored_prediction)
                }

                for feature_name, features in candidate_features.items():
                    model = RidgeRegressor().fit(features.loc[fit_mask], training[metric])
                    candidate_predictions[feature_name] = (
                        model.predict(features.loc[fit_mask]),
                        model.predict(features.loc[common_score_mask]),
                    )

                for feature_name, (training_prediction, scored_prediction) in candidate_predictions.items():
                    training_prediction = _clip_metric_prediction(training_prediction, metric)
                    scored_prediction = _clip_metric_prediction(scored_prediction, metric)
                    lower, upper = _prediction_bounds(
                        training[metric].to_numpy(), training_prediction, scored_prediction, metric
                    )
                    actual = scored[metric].to_numpy()
                    for partition in ("validation", "test"):
                        partition_mask = scored["partition"].eq(partition).to_numpy()
                        if not partition_mask.any():
                            continue
                        rows.append(
                            {
                                "host": host,
                                "metric": metric,
                                "feature_set": feature_name,
                                "window_weeks": history_weeks,
                                "training_start": training_start,
                                "prediction_start": scored.loc[partition_mask, "_time"].min(),
                                "prediction_end": scored.loc[partition_mask, "_time"].max() + CADENCE,
                                "partition": partition,
                                "observations": int(partition_mask.sum()),
                                "mae": float(np.mean(np.abs(actual[partition_mask] - scored_prediction[partition_mask]))),
                                "mean_bias": float(np.mean(actual[partition_mask] - scored_prediction[partition_mask])),
                                "interval_coverage": float(
                                    np.mean(
                                        (actual[partition_mask] >= lower[partition_mask])
                                        & (actual[partition_mask] <= upper[partition_mask])
                                    )
                                ),
                                "mean_interval_width": float(np.mean(upper[partition_mask] - lower[partition_mask])),
                            }
                        )
            prediction_start = prediction_end

    return pd.DataFrame(rows)


def summarize_stage_a_ablation(results: pd.DataFrame) -> pd.DataFrame:
    """Create observation-weighted validation/test summaries."""

    def summarize(group: pd.DataFrame) -> pd.Series:
        weights = group["observations"].to_numpy(float)
        return pd.Series(
            {
                "prediction_blocks": len(group),
                "observations": int(weights.sum()),
                "mae": np.average(group["mae"], weights=weights),
                "mean_bias": np.average(group["mean_bias"], weights=weights),
                "interval_coverage": np.average(group["interval_coverage"], weights=weights),
                "mean_interval_width": np.average(group["mean_interval_width"], weights=weights),
            }
        )

    return (
        results.groupby(["partition", "host", "feature_set", "window_weeks"], observed=True)
        .apply(summarize, include_groups=False)
        .reset_index()
    )


def select_stage_a_candidates(summary: pd.DataFrame) -> pd.DataFrame:
    """Choose lowest validation MAE per host, then attach untouched test metrics."""
    validation = summary[summary["partition"].eq("validation")]
    selected = (
        validation.sort_values(["host", "mae", "mean_interval_width"])
        .groupby("host", as_index=False)
        .first()[["host", "feature_set", "window_weeks", "mae", "interval_coverage", "mean_interval_width"]]
        .rename(
            columns={
                "mae": "validation_mae",
                "interval_coverage": "validation_interval_coverage",
                "mean_interval_width": "validation_interval_width",
            }
        )
    )
    test = summary[summary["partition"].eq("test")][
        ["host", "feature_set", "window_weeks", "mae", "mean_bias", "interval_coverage", "mean_interval_width"]
    ].rename(
        columns={
            "mae": "test_mae",
            "mean_bias": "test_mean_bias",
            "interval_coverage": "test_interval_coverage",
            "mean_interval_width": "test_interval_width",
        }
    )
    return selected.merge(test, on=["host", "feature_set", "window_weeks"], how="left")


def fit_selected_stage_a_predictions(
    frame: pd.DataFrame,
    selected_candidates: pd.DataFrame,
    metric: str = "Avg_CPU",
    refit_weeks: int = 1,
) -> pd.DataFrame:
    """Apply each host's validation-selected configuration point in time."""
    result = frame.copy()
    prefix = metric.replace(" ", "_").lower()
    output_prefix = f"selected_{prefix}"
    for suffix in ("expected", "lower", "upper", "residual", "residual_z"):
        result[f"{output_prefix}_{suffix}"] = np.nan
    result[f"{output_prefix}_train_start"] = pd.Series(pd.NaT, index=result.index, dtype="datetime64[ns, UTC]")
    result[f"{output_prefix}_fit_time"] = pd.Series(pd.NaT, index=result.index, dtype="datetime64[ns, UTC]")
    result[f"{output_prefix}_feature_set"] = pd.Series(pd.NA, index=result.index, dtype="string")
    result[f"{output_prefix}_window_weeks"] = np.nan

    feature_modes = {
        "lags_rolling": "none",
        "daily_fourier": "daily",
        "daily_weekly_fourier": "daily_weekly",
    }
    refit_interval = pd.Timedelta(weeks=refit_weeks)

    for selection in selected_candidates.itertuples(index=False):
        host = selection.host
        feature_set = selection.feature_set
        history_weeks = int(selection.window_weeks)
        host_frame = result[result["host"].eq(host)].sort_values("_time")
        coverage = host_frame.loc[~host_frame["outside_host_coverage"]]
        first_prediction_time = coverage["_time"].min() + pd.Timedelta(weeks=history_weeks)
        last_time = coverage["_time"].max()
        features = None
        if feature_set != "hour_of_week":
            features = stage_a_features(host_frame, metric, fourier_mode=feature_modes[feature_set])

        prediction_start = first_prediction_time
        while prediction_start <= last_time:
            prediction_end = prediction_start + refit_interval
            training_start = prediction_start - pd.Timedelta(weeks=history_weeks)
            fit_mask = (
                host_frame["_time"].ge(training_start)
                & host_frame["_time"].lt(prediction_start)
                & ~host_frame["outside_host_coverage"]
                & ~host_frame["severity"].eq("critical")
                & host_frame[metric].notna()
            )
            score_mask = (
                host_frame["_time"].ge(prediction_start)
                & host_frame["_time"].lt(prediction_end)
                & ~host_frame["outside_host_coverage"]
            )
            if fit_mask.sum() < 7 * 24 * 4 or not score_mask.any():
                prediction_start = prediction_end
                continue

            training = host_frame.loc[fit_mask]
            scored = host_frame.loc[score_mask]
            if feature_set == "hour_of_week":
                training_hour = (
                    training["_time"].dt.dayofweek * 96 + training["_time"].dt.hour * 4 + training["_time"].dt.minute // 15
                )
                scored_hour = scored["_time"].dt.dayofweek * 96 + scored["_time"].dt.hour * 4 + scored["_time"].dt.minute // 15
                seasonal = training.assign(hour_of_week=training_hour).groupby("hour_of_week")[metric].median()
                fallback = training[metric].median()
                training_prediction = training_hour.map(seasonal).fillna(fallback).to_numpy()
                scored_prediction = scored_hour.map(seasonal).fillna(fallback).to_numpy()
            else:
                model = RidgeRegressor().fit(features.loc[fit_mask], training[metric])
                training_prediction = model.predict(features.loc[fit_mask])
                scored_prediction = model.predict(features.loc[score_mask])

            training_prediction = _clip_metric_prediction(training_prediction, metric)
            scored_prediction = _clip_metric_prediction(scored_prediction, metric)
            lower, upper = _prediction_bounds(training[metric].to_numpy(), training_prediction, scored_prediction, metric)
            training_residual = training[metric].to_numpy() - training_prediction
            residual_center = float(np.nanmedian(training_residual))
            residual_spread = float(1.4826 * np.nanmedian(np.abs(training_residual - residual_center)))
            residual_spread = max(residual_spread, 1e-6)
            actual = scored[metric].to_numpy()
            scored_index = scored.index

            result.loc[scored_index, f"{output_prefix}_expected"] = scored_prediction
            result.loc[scored_index, f"{output_prefix}_lower"] = lower
            result.loc[scored_index, f"{output_prefix}_upper"] = upper
            result.loc[scored_index, f"{output_prefix}_residual"] = actual - scored_prediction
            result.loc[scored_index, f"{output_prefix}_residual_z"] = (
                actual - scored_prediction - residual_center
            ) / residual_spread
            result.loc[scored_index, f"{output_prefix}_train_start"] = training_start
            result.loc[scored_index, f"{output_prefix}_fit_time"] = prediction_start
            result.loc[scored_index, f"{output_prefix}_feature_set"] = feature_set
            result.loc[scored_index, f"{output_prefix}_window_weeks"] = history_weeks
            prediction_start = prediction_end

    return result


def add_future_target(frame: pd.DataFrame) -> pd.DataFrame:
    result = frame.copy().sort_values(["host", "_time"])
    targets = pd.Series(np.nan, index=result.index, dtype=float)
    for _, index in result.groupby("host", sort=False).groups.items():
        host_frame = result.loc[index].sort_values("_time")
        future_flags = pd.concat([host_frame["is_failure"].shift(-step) for step in range(1, PREDICTION_HORIZON + 1)], axis=1)
        future_times = pd.concat([host_frame["_time"].shift(-step) for step in range(1, PREDICTION_HORIZON + 1)], axis=1)
        expected_times = pd.concat([host_frame["_time"] + step * CADENCE for step in range(1, PREDICTION_HORIZON + 1)], axis=1)
        valid = future_flags.notna().all(axis=1) & future_times.eq(expected_times.to_numpy()).all(axis=1)
        values = future_flags.any(axis=1).astype(float).where(valid)
        targets.loc[host_frame.index] = values.to_numpy()
    result["future_failure_60m"] = targets
    return result


def stage_b_features(frame: pd.DataFrame) -> pd.DataFrame:
    features = fourier_features(frame["_time"], prefix="time_")
    features["memory_capacity_gb"] = frame["memTotalGB"]
    features["memory_used_pct"] = frame["memory_used_pct"]
    features["cpu_distance_to_warning"] = CPU_WARNING_PCT - frame["Avg_CPU"]
    features["memory_distance_to_warning"] = MEMORY_WARNING_PCT - frame["memory_used_pct"]
    features["queue_distance_to_warning"] = frame["queue_warning_threshold"] - frame["Avg Queue"]
    features["swap_out_delta"] = frame["swap_out_delta"]
    features["missing_metric_count"] = frame["missing_metric_count"]

    for metric in STAGE_A_METRICS:
        key = metric.replace(" ", "_").lower()
        raw = frame[metric]
        residual = frame[f"{key}_residual_z"]
        features[f"{key}_current"] = raw
        features[f"{key}_lag_1"] = raw.groupby(frame["host"], sort=False).shift(1)
        features[f"{key}_lag_4"] = raw.groupby(frame["host"], sort=False).shift(4)
        features[f"{key}_residual_z"] = residual
        features[f"{key}_residual_z_lag_1"] = residual.groupby(frame["host"], sort=False).shift(1)
        features[f"{key}_residual_z_mean_4"] = residual.groupby(frame["host"], sort=False).transform(
            lambda series: series.shift(1).rolling(4, min_periods=2).mean()
        )
        features[f"{key}_residual_z_slope_4"] = residual - residual.groupby(frame["host"], sort=False).shift(4)

    for host in SELECTED_HOSTS[1:]:
        features[f"host__{host}"] = frame["host"].eq(host).astype(float)
    return features


def select_probability_threshold(target: pd.Series, probability: np.ndarray) -> float:
    best_threshold, best_f1 = 0.5, -1.0
    labels = target.to_numpy(int)
    for threshold in np.linspace(0.05, 0.95, 181):
        predicted = probability >= threshold
        tp = np.sum(predicted & (labels == 1))
        fp = np.sum(predicted & (labels == 0))
        fn = np.sum(~predicted & (labels == 1))
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        if f1 > best_f1:
            best_threshold, best_f1 = float(threshold), float(f1)
    return best_threshold


def average_precision(target: np.ndarray, probability: np.ndarray) -> float:
    positives = int(target.sum())
    if positives == 0:
        return np.nan
    order = np.argsort(-probability)
    sorted_target = target[order]
    cumulative_precision = np.cumsum(sorted_target) / np.arange(1, len(sorted_target) + 1)
    return float((cumulative_precision * sorted_target).sum() / positives)


def classification_metrics(target: pd.Series, probability: pd.Series, threshold: float) -> dict[str, float]:
    labels = target.to_numpy(int)
    probabilities = probability.to_numpy(float)
    predicted = probabilities >= threshold
    tp = int(np.sum(predicted & (labels == 1)))
    fp = int(np.sum(predicted & (labels == 0)))
    fn = int(np.sum(~predicted & (labels == 1)))
    tn = int(np.sum(~predicted & (labels == 0)))
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "observations": len(labels),
        "positive_rate": labels.mean(),
        "threshold": threshold,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "average_precision": average_precision(labels, probabilities),
        "brier_score": float(np.mean((probabilities - labels) ** 2)),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
    }


def evaluate_models(frame: pd.DataFrame, partition: str = "test") -> pd.DataFrame:
    rows = []
    eligible = frame[frame["partition"].eq(partition) & frame["future_failure_60m"].notna()]
    for model_name, probability_column, threshold_column in (
        ("two_stage", "two_stage_probability", "two_stage_threshold"),
        ("direct", "direct_probability", "direct_threshold"),
    ):
        threshold = float(frame[threshold_column].dropna().iloc[0])
        for host_name, group in [("ALL", eligible), *eligible.groupby("host", sort=False)]:
            rows.append(
                {
                    "model": model_name,
                    "host": host_name,
                    **classification_metrics(group["future_failure_60m"], group[probability_column], threshold),
                }
            )
    return pd.DataFrame(rows)


def fft_periodogram(frame: pd.DataFrame, metric: str = "Avg_CPU") -> pd.DataFrame:
    """Training-only FFT diagnostic; interpolated values are diagnostic only."""
    rows = []
    training = frame[frame["partition"].eq("stage_a_train")]
    for host, group in training.groupby("host", sort=False):
        series = group.sort_values("_time").set_index("_time")[metric].astype(float)
        series = series.interpolate(limit=4, limit_area="inside").dropna()
        if len(series) < 672:
            continue
        values = series.to_numpy()
        x = np.arange(len(values))
        trend = np.polyval(np.polyfit(x, values, 1), x)
        transformed = np.fft.rfft((values - trend) * np.hanning(len(values)))
        frequency = np.fft.rfftfreq(len(values), d=0.25)
        with np.errstate(divide="ignore", invalid="ignore"):
            period_hours = 1.0 / frequency
        power = np.abs(transformed) ** 2
        keep = (period_hours >= 2) & (period_hours <= 24 * 14) & np.isfinite(period_hours)
        host_spectrum = pd.DataFrame({"host": host, "metric": metric, "period_hours": period_hours[keep], "power": power[keep]})
        host_spectrum["relative_power"] = host_spectrum["power"] / host_spectrum["power"].max()
        rows.append(host_spectrum)
    return pd.concat(rows, ignore_index=True)


def top_fft_periods(spectrum: pd.DataFrame, count: int = 8) -> pd.DataFrame:
    return (
        spectrum.sort_values(["host", "relative_power"], ascending=[True, False])
        .groupby("host", as_index=False)
        .head(count)
        .assign(period_days=lambda frame: frame["period_hours"] / 24)[
            ["host", "metric", "period_hours", "period_days", "relative_power"]
        ]
        .reset_index(drop=True)
    )


def stage_a_test_metrics(frame: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for host, host_frame in frame.groupby("host", sort=False):
        test = host_frame[host_frame["partition"].eq("test")]
        for metric in STAGE_A_METRICS:
            key = metric.replace(" ", "_").lower()
            fit_time_column = "selected_avg_cpu_fit_time" if metric == "Avg_CPU" else "stage_a_fit_time"
            train_start_column = "selected_avg_cpu_train_start" if metric == "Avg_CPU" else "stage_a_train_start"
            observed = test[metric]
            valid = observed.notna() & test[f"{key}_expected"].notna()
            seasonal_prediction = pd.Series(np.nan, index=test.index, dtype=float)
            for fit_time, score_block in test.loc[valid].groupby(fit_time_column, sort=False):
                training_start = score_block[train_start_column].iloc[0]
                training = host_frame[host_frame["_time"].ge(training_start) & host_frame["_time"].lt(fit_time)].copy()
                training["hour_of_week"] = (
                    training["_time"].dt.dayofweek * 96 + training["_time"].dt.hour * 4 + training["_time"].dt.minute // 15
                )
                score_hour = (
                    score_block["_time"].dt.dayofweek * 96
                    + score_block["_time"].dt.hour * 4
                    + score_block["_time"].dt.minute // 15
                )
                seasonal = training.groupby("hour_of_week")[metric].median()
                seasonal_prediction.loc[score_block.index] = score_hour.map(seasonal).fillna(training[metric].median())
            rows.append(
                {
                    "host": host,
                    "metric": metric,
                    "test_observations": int(valid.sum()),
                    "hour_of_week_mae": float((observed[valid] - seasonal_prediction[valid]).abs().mean()),
                    "stage_a_mae": float((observed[valid] - test.loc[valid, f"{key}_expected"]).abs().mean()),
                    "stage_a_interval_coverage": float(
                        observed[valid].between(test.loc[valid, f"{key}_lower"], test.loc[valid, f"{key}_upper"]).mean()
                    ),
                }
            )
    return pd.DataFrame(rows)


def run_experiment(csv_path: str | Path = "3monts.csv") -> dict[str, object]:
    frame = load_selected_hosts(csv_path)
    frame = classify_coverage(frame)
    frame = add_threshold_labels(frame)
    frame, cutoffs = assign_time_partitions(frame)
    spectrum = fft_periodogram(frame)
    stage_a_ablation = run_stage_a_ablation(frame)
    stage_a_ablation_summary = summarize_stage_a_ablation(stage_a_ablation)
    stage_a_selected_candidates = select_stage_a_candidates(stage_a_ablation_summary)
    frame, stage_a_models = fit_stage_a_rolling(frame)
    frame = add_future_target(frame)
    frame = fit_selected_stage_a_predictions(frame, stage_a_selected_candidates, metric="Avg_CPU")
    for suffix in ("expected", "lower", "upper", "residual", "residual_z"):
        selected_column = f"selected_avg_cpu_{suffix}"
        frame[f"avg_cpu_{suffix}"] = frame[selected_column].combine_first(frame[f"avg_cpu_{suffix}"])
    features = stage_b_features(frame)

    train_mask = frame["partition"].eq("stage_b_train") & frame["future_failure_60m"].notna()
    validation_mask = frame["partition"].eq("validation") & frame["future_failure_60m"].notna()

    two_stage = LogisticRegressor().fit(features.loc[train_mask], frame.loc[train_mask, "future_failure_60m"])
    residual_columns = [column for column in features if "residual" in column]
    direct_columns = [column for column in features if column not in residual_columns]
    direct = LogisticRegressor().fit(features.loc[train_mask, direct_columns], frame.loc[train_mask, "future_failure_60m"])

    frame["two_stage_probability"] = two_stage.predict_proba(features)
    frame["direct_probability"] = direct.predict_proba(features[direct_columns])
    two_stage_threshold = select_probability_threshold(
        frame.loc[validation_mask, "future_failure_60m"], frame.loc[validation_mask, "two_stage_probability"].to_numpy()
    )
    direct_threshold = select_probability_threshold(
        frame.loc[validation_mask, "future_failure_60m"], frame.loc[validation_mask, "direct_probability"].to_numpy()
    )
    frame["two_stage_threshold"] = two_stage_threshold
    frame["direct_threshold"] = direct_threshold
    frame["two_stage_predictive_warning"] = frame["two_stage_probability"].ge(two_stage_threshold)
    frame["direct_predictive_warning"] = frame["direct_probability"].ge(direct_threshold)

    return {
        "data": frame,
        "cutoffs": cutoffs,
        "fft_spectrum": spectrum,
        "fft_top_periods": top_fft_periods(spectrum),
        "stage_a_ablation": stage_a_ablation,
        "stage_a_ablation_summary": stage_a_ablation_summary,
        "stage_a_selected_candidates": stage_a_selected_candidates,
        "stage_a_models": stage_a_models,
        "stage_a_metrics": stage_a_test_metrics(frame),
        "stage_b_features": features,
        "two_stage_model": two_stage,
        "direct_model": direct,
        "evaluation": evaluate_models(frame),
        "two_stage_coefficients": two_stage.coefficient_table(),
        "direct_coefficients": direct.coefficient_table(),
    }


if __name__ == "__main__":
    experiment = run_experiment()
    print("Selected hosts:", ", ".join(SELECTED_HOSTS))
    print("\nTime cutoffs:")
    print(pd.Series(experiment["cutoffs"]))
    print("\nTop FFT periods:")
    print(experiment["fft_top_periods"].to_string(index=False))
    print("\nStage A test metrics:")
    print(experiment["stage_a_metrics"].to_string(index=False))
    print("\nStage B test metrics:")
    print(experiment["evaluation"].to_string(index=False))
