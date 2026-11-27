"""
The MoE pipeline from All_hosts_semisupervised_v2.ipynb, as functions the prediction
and monitoring services import, so serving and retraining can't drift from the notebook.

Four experts per host, each a TimeSeriesOD(OCSVM) on its own subset of nine features;
a bucket is flagged when any expert flags it (the notebook's max-pooling, cell 23).
Truth is the notebook's threshold rules (compute_status_df, cell 11).

Input is one host's cleaned readings: indexed by time, one column per cleaned metric
name (the `metric_name` values ingestion_cleaning writes).
"""

from __future__ import annotations

from pathlib import Path

import joblib
import numpy as np
import pandas as pd

# Cleaned metric name -> the notebook's column name (cell 4).
RENAME_MAP = {
    "Avg Queue": "avg_queue",
    "Avg Wait": "avg_wait",
    "Avg_CPU": "avg_cpu",
    "BandwPct": "bandwidth_pct",
    "LoadAvg": "load_avg",
    "Req/S": "req_per_sec",
    "Write/S": "writes_per_sec",
    "memFreeGB": "mem_free_gb",
    "memTotalGB": "mem_total_gb",
    "memUsedGB": "mem_used_gb",
    "pgSwapOutGB": "pg_swap_out_gb",
}
RAW_COLS = list(RENAME_MAP.values())

FEATURE_COLS = [
    "avg_queue",
    "avg_wait",
    "avg_cpu",
    "bandwidth_pct",
    "req_per_sec",
    "writes_per_sec",
    "load_avg_per_core",
    "mem_used_pct",
    "pg_swap_out_gb_inc",
]

# Bundle key -> (output column, the features that expert reads) (cell 22).
EXPERTS = {
    "cpu_status": ("cpu", ["load_avg_per_core", "pg_swap_out_gb_inc", "avg_cpu"]),
    "iowait_status": ("iowait", ["avg_queue", "avg_wait"]),
    "load_status": ("load", ["load_avg_per_core"]),
    "swap_status": ("swap", ["pg_swap_out_gb_inc"]),
}
STATUSES = [column for column, _ in EXPERTS.values()]

# Cell 6. A host not listed counts as one core, as in the notebook.
CPU_CORES = {
    "7615.stm.domain.net": 4,
    "4820.hkg.domain.net": 4,
    "4595.ldn.domain.net": 4,
    "3937.stm.domain.net": 4,
    "5257.sng.domain.net": 4,
    "2766.tky.domain.net": 4,
    "0236.zur.domain.net": 4,
    "4826.syd.domain.net": 4,
    "4232.ldn.domain.net": 4,
    "3837.ldn.domain.net": 4,
    "2138.stm.domain.net": 8,
    "8649.stm.domain.net": 8,
    "1605.ldn.domain.net": 8,
    "8924.zur.domain.net": 8,
    "9217.sng.domain.net": 8,
    "1853.tky.domain.net": 4,
    "8151.hkg.domain.net": 4,
    "4097.syd.domain.net": 4,
    "1045.ldn.domain.net": 8,
    "9484.ldn.domain.net": 8,
    "0669.ash.domain.net": 4,
    "9367.ash.domain.net": 4,
    "9106.she.domain.net": 4,
    "8604.she.domain.net": 4,
}


def raw_frame(readings: pd.DataFrame, state: dict | None = None) -> pd.DataFrame:
    """
    The notebook's raw columns with zero and missing readings filled (cell 5). With no
    state that is ffill then bfill over the whole history; streaming, gaps take the last
    reading the previous call carried over, as the evaluation notebook's online loop does.
    """
    raw = readings.rename(columns=RENAME_MAP).reindex(columns=RAW_COLS).sort_index().astype(float).replace(0, np.nan)
    if state is None:
        return raw.ffill().bfill()
    seed = pd.DataFrame([state["last"]], columns=RAW_COLS, index=[raw.index.min() - pd.Timedelta(seconds=1)])
    return pd.concat([seed, raw]).ffill().iloc[1:]


def host_features(readings: pd.DataFrame, host: str, state: dict | None = None) -> tuple[pd.DataFrame, dict]:
    """
    The nine features (cells 6-8) and the state to pass to the next call. Streaming
    callers pass the previous state (or seed_state for the first batch) so gap filling
    and the swap streak carry across batches.
    """
    raw = raw_frame(readings, state)
    swap = raw["pg_swap_out_gb"]
    prev_swap = np.nan if state is None else state["last"]["pg_swap_out_gb"]
    is_inc = swap.diff().gt(0)
    if len(swap):
        is_inc.iloc[0] = bool(swap.iloc[0] > prev_swap)
    blocks = (is_inc != is_inc.shift()).cumsum()
    streak = is_inc.astype(int).groupby(blocks).cumsum()
    if state is not None and len(streak) and is_inc.iloc[0]:
        streak[blocks == blocks.iloc[0]] += state["streak"]

    features = raw[["avg_queue", "avg_wait", "avg_cpu", "bandwidth_pct", "req_per_sec", "writes_per_sec"]].copy()
    features["load_avg_per_core"] = raw["load_avg"] / CPU_CORES.get(host, 1)
    features["mem_used_pct"] = raw["mem_used_gb"] / raw["mem_total_gb"] * 100
    features["pg_swap_out_gb_inc"] = streak
    if not len(raw):
        return features[FEATURE_COLS], state or {}
    last = raw.iloc[-1]
    return features[FEATURE_COLS], {"last": {c: float(last[c]) for c in RAW_COLS}, "streak": int(streak.iloc[-1])}


def seed_state(bundle: dict, host: str) -> dict:
    """The first batch's carry-over: the host's last training readings (the bundle's baseline)."""
    baseline = bundle["baseline"][host]
    return {"last": {c: float(baseline[c]) for c in RAW_COLS}, "streak": 0}


def status(features: pd.DataFrame) -> pd.DataFrame:
    """The critical rules (cell 11): one bool column per expert, plus `critical` for any."""
    out = pd.DataFrame(index=features.index)
    out["cpu"] = features["avg_cpu"].rolling(2, min_periods=1).mean() > 90
    out["iowait"] = features["avg_wait"].rolling(2, min_periods=1).mean() > 30
    out["load"] = features["load_avg_per_core"] > 2
    out["swap"] = features["pg_swap_out_gb_inc"] > 1
    out["critical"] = out[STATUSES].any(axis=1)
    return out


def train(readings_by_host: dict[str, pd.DataFrame], version: str) -> dict:
    """
    Fit a scaler and the four experts per host on its history with critical rows masked
    out (cells 14 and 22). The bundle has the notebook's shape plus version and range.
    """
    from pyod.models.ts_od import TimeSeriesOD
    from sklearn.preprocessing import StandardScaler

    bundle = {"version": version, "scaler": {}, "baseline": {}, "moe": {}}
    bundle["moe"] = {key: {"metrics": metrics, "model": {}} for key, (_, metrics) in EXPERTS.items()}
    starts, ends = [], []
    for host, readings in sorted(readings_by_host.items()):
        features, _ = host_features(readings, host)
        clean = features.mask(status(features)["critical"]).ffill().bfill()
        scaler = StandardScaler().fit(clean)
        X = scaler.transform(clean)
        bundle["scaler"][host] = scaler
        bundle["baseline"][host] = raw_frame(readings).iloc[-1]
        for key, (_, metrics) in EXPERTS.items():
            model = TimeSeriesOD(detector="OCSVM", window_size=1, step=1, score_aggregation="max", contamination=0.005)
            bundle["moe"][key]["model"][host] = model.fit(X[:, [FEATURE_COLS.index(m) for m in metrics]])
        starts.append(features.index.min())
        ends.append(features.index.max())
    bundle["trained_from"] = min(starts).isoformat() if starts else None
    bundle["trained_to"] = max(ends).isoformat() if ends else None
    return bundle


def score(bundle: dict, host: str, features: pd.DataFrame) -> pd.DataFrame:
    """
    Each expert's flag, `flagged` when any fires, and `score`: the highest expert's
    anomaly probability, the number the judge confirms against.
    """
    X = bundle["scaler"][host].transform(features[FEATURE_COLS])
    out = pd.DataFrame(index=features.index)
    probs = []
    for key, (column, metrics) in EXPERTS.items():
        model = bundle["moe"][key]["model"][host]
        sub = X[:, [FEATURE_COLS.index(m) for m in metrics]]
        out[column] = model.predict(sub).astype(bool)
        probs.append(model.predict_proba(sub)[:, 1])
    out["flagged"] = out[STATUSES].any(axis=1)
    out["score"] = np.max(probs, axis=0)
    return out


def load(path) -> dict:
    """A bundle from disk. The notebook's export has no version, so its file name stands in."""
    bundle = joblib.load(path)
    bundle.setdefault("version", Path(path).stem)
    return bundle


def _demo() -> None:
    times = pd.date_range("2026-08-01", periods=400, freq="15min", tz="UTC")
    rng = np.random.default_rng(0)
    readings = pd.DataFrame({metric: rng.uniform(1, 10, len(times)) for metric in RENAME_MAP}, index=times)
    readings["memTotalGB"], readings["memUsedGB"], readings["LoadAvg"] = 16.0, 8.0, 2.0
    readings["pgSwapOutGB"] = 5.0
    readings.iloc[10:14, readings.columns.get_loc("pgSwapOutGB")] = [6, 7, 8, 9]  # three rises after 5
    readings.iloc[20, readings.columns.get_loc("Avg_CPU")] = 0  # a zero reads as missing: ffilled

    features, state = host_features(readings, "4595.ldn.domain.net")
    assert features["pg_swap_out_gb_inc"].iloc[9:15].tolist() == [0, 1, 2, 3, 4, 0]
    assert features["avg_cpu"].iloc[20] == features["avg_cpu"].iloc[19]
    assert features["load_avg_per_core"].iloc[0] == 0.5 and features["mem_used_pct"].iloc[0] == 50
    assert status(features)["swap"].iloc[9:15].tolist() == [False, False, True, True, True, False]

    # Streaming in two halves gives the same features as one pass.
    first, carry = host_features(readings.iloc[:12], "4595.ldn.domain.net")
    second, _ = host_features(readings.iloc[12:], "4595.ldn.domain.net", carry)
    pd.testing.assert_frame_equal(pd.concat([first, second]), features, check_freq=False)
    assert state["streak"] == 0 and state["last"]["pg_swap_out_gb"] == 5.0

    bundle = train({"4595.ldn.domain.net": readings}, "demo")
    scored = score(bundle, "4595.ldn.domain.net", features)
    assert list(scored.columns) == [*STATUSES, "flagged", "score"] and scored["score"].between(0, 1).all()
    assert scored["flagged"].sum() < len(scored) * 0.1  # a 0.5% contamination model flags few rows
    print("moe self-check passed")


if __name__ == "__main__":
    _demo()
