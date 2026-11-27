"""
Forecast every metric of every host, and say for each whether it will breach.

For each (host, metric) series the service holds, Chronos-2 forecasts the next
12 hours as 9 deciles. For the metrics the pipeline defines a breach on, the
deciles become the chance of a sustained breach within 1, 4 and 12 hours, using
ml/forecasting/breach_forecast.ipynb's scoring unchanged. Pure numpy/pandas, so
it is tested without the model.

Breach definitions are the risk model's (gradient_boosted_risk.config.THRESHOLDS):
CPU has a fixed line; the rest use the host's own 99th percentile, here over
the history this service holds. Memory, bandwidth and request metrics have no
breach definition there (memory is reported in whole GB, so its percentile is
degenerate), so they are forecast without one.
"""

import io
import math
from dataclasses import dataclass

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view

FREQ = "15min"
STEPS_PER_HOUR = 4
CONTEXT = 2688  # history the model reads: 28 days, as in the notebook
MIN_HISTORY = 96  # one day before a series is forecast at all
FORECAST_STEPS = 48  # 12 hours: the longest horizon
HORIZONS_H = (1, 4, 12)
DECILES = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]
MIN_EXCEEDANCE, MAX_EXCEEDANCE = 0.0005, 0.10  # the risk model's limits on a usable percentile line


@dataclass(frozen=True)
class Breach:
    kind: str  # "static": a fixed line; "quantile": the host's own percentile
    level: float  # the line, or the percentile
    sustain: int  # 15-minute buckets in a row over the line


def _sustain(ten_minute_buckets: int) -> int:
    """The risk model counts 10-minute buckets; the same duration on this 15-minute grid, rounded up."""
    return math.ceil(ten_minute_buckets * 10 / 15)


BREACHES = {
    "Avg_CPU": Breach("static", 80.0, _sustain(3)),
    "LoadAvg": Breach("quantile", 0.99, _sustain(3)),
    "Avg Queue": Breach("quantile", 0.99, _sustain(2)),
    "Avg Wait": Breach("quantile", 0.99, _sustain(1)),
    "pgSwapOutGB": Breach("quantile", 0.99, _sustain(3)),
}

RECENT = 16  # readings (4 h) the recurrence table counts

# Avg Wait and Avg Queue breach in bursts that the forecast's band smooths away, so their chance also comes
# from what followed in the export: by how many of the last RECENT readings were at or over the line (the
# last entry is that count or more), the share of moments followed by a new breach within each horizon.
# Fitted and checked by ml/forecasting/backtest_recurrence.py; do not edit by hand.
RECURRENCE: dict[str, dict[int, list[float]]] = {
    "Avg Wait": {
        1: [0.034, 0.055, 0.211, 0.384, 0.484, 0.684, 0.684, 0.684, 0.833],
        4: [0.125, 0.185, 0.455, 0.79, 0.844, 0.938, 0.982, 0.99, 0.99],
        12: [0.308, 0.445, 0.719, 0.954, 0.99, 0.99, 0.99, 0.99, 0.99],
    },
    "Avg Queue": {
        1: [0.001, 0.012, 0.04, 0.079, 0.137, 0.216, 0.326, 0.442, 0.526],
        4: [0.005, 0.035, 0.118, 0.196, 0.347, 0.5, 0.674, 0.814, 0.956],
        12: [0.018, 0.082, 0.224, 0.348, 0.505, 0.75, 0.848, 0.953, 0.985],
    },
}


def recent_over(observed: np.ndarray, line: float) -> int:
    """How many of the last RECENT readings are at or over the line. A missing reading is not over it."""
    return int((observed[-RECENT:] >= line).sum())


def recurrence_chance(metric: str, count: int) -> dict[int, float] | None:
    """The table's chance of a new breach per horizon for this count; None for a metric without a table."""
    table = RECURRENCE.get(metric)
    return None if table is None else {h: row[min(count, len(row) - 1)] for h, row in table.items()}


class History:
    """Every (host, metric) series on the 15-minute grid, the newest CONTEXT buckets."""

    def __init__(self, context: int = CONTEXT) -> None:
        self._context = context
        # time x (host, metric); the column names match what add_batch pivots to, so batches merge in.
        self.frame = pd.DataFrame(
            columns=pd.MultiIndex.from_tuples([], names=["host_id", "metric_name"]),
            index=pd.DatetimeIndex([], tz="UTC"),
            dtype="float32",
        )

    def _held(self, t: pd.Timestamp, col: tuple[str, str]) -> float:
        return float(self.frame.at[t, col]) if t in self.frame.index and col in self.frame.columns else math.nan

    def _note(self, wide: pd.DataFrame, record: dict) -> None:
        """Note the value each cell of `wide` is about to overwrite. The first value noted for a cell is kept."""
        for col in wide.columns:
            for t in wide.index[wide[col].notna()]:
                record.setdefault((t, *col), self._held(t, col))

    def restore(self, record: dict) -> int:
        """Write the noted values back into the cells still held, then empty the record. Returns cells written."""
        # ponytail: the record is in memory like the history it protects, so a restart forgets both.
        written = 0
        for (t, host, metric), value in record.items():
            if t in self.frame.index and (host, metric) in self.frame.columns:
                self.frame.at[t, (host, metric)] = value
                written += 1
        record.clear()
        return written

    def add_batch(self, cleaned_csv: bytes, record: dict | None = None) -> int:
        """
        Fold one cleaned batch (event_time, host_id, metric_name, value) in. Returns readings added.
        With a record, the cells this batch overwrites are first noted in it (see restore).
        """
        rows = pd.read_csv(io.BytesIO(cleaned_csv)).dropna(subset=["value"])
        if rows.empty:
            return 0
        wide = rows.pivot_table(index="event_time", columns=["host_id", "metric_name"], values="value", aggfunc="mean")
        wide.index = pd.to_datetime(wide.index, utc=True)
        if record is not None:
            self._note(wide, record)
        # A seed or replay that starts over ends before what is held: the readings it passed are
        # from an earlier pass and would put the forecast origin ahead of the replay. Injections and
        # live one-row batches are too short to look like this.
        if len(wide) >= MIN_HISTORY and len(self.frame) and wide.index[-1] < self.frame.index[-1]:
            self.frame = self.frame[self.frame.index <= wide.index[-1]]
        # A newer batch wins for a bucket both carry.
        merged = wide.combine_first(self.frame).sort_index(axis=0).sort_index(axis=1)
        self.frame = merged.asfreq(FREQ).iloc[-self._context :].astype("float32")
        return int(wide.notna().sum().sum())

    @property
    def hosts(self) -> list[str]:
        return sorted(set(self.frame.columns.get_level_values(0))) if len(self.frame.columns) else []


def exceed_prob(q: np.ndarray, thr: np.ndarray) -> np.ndarray:
    """P(value >= thr) per forecast step. q: (n, steps, 9) sorted deciles, thr: (n,). From the notebook."""
    t = thr[:, None]
    eps = 1e-6 * (np.abs(t) + 1)
    q10, q50, q90 = q[..., 0], q[..., 4], q[..., 8]
    idx = (q < t[..., None]).sum(-1)  # deciles below the threshold, 0..9
    j = np.clip(idx, 1, 8)
    lo = np.take_along_axis(q, (j - 1)[..., None], -1)[..., 0]
    hi = np.take_along_axis(q, j[..., None], -1)[..., 0]
    F = 0.1 * j + 0.1 * (t - lo) / np.maximum(hi - lo, eps)  # CDF at the threshold, between two deciles
    F = np.where(idx == 0, 0.1 * np.exp(np.minimum(0, -(q10 - t) / np.maximum(q50 - q10, eps))), F)
    F = np.where(idx == 9, 1 - 0.1 * np.exp(np.minimum(0, -(t - q90) / np.maximum(q90 - q50, eps))), F)
    return np.clip(1 - F, 0, 1)


def breach_scores(q: np.ndarray, recent: np.ndarray, threshold: np.ndarray, sustain: int) -> np.ndarray:
    """
    (n, len(HORIZONS_H)) chances of `sustain` buckets in a row over `threshold`. q: (n, FORECAST_STEPS, 9)
    deciles; recent: (n, sustain - 1) last observed values, so a run already over the line can finish
    inside the forecast, as the notebook's labels allow.
    """
    p = exceed_prob(q, threshold)
    already = (np.nan_to_num(recent, nan=-np.inf) >= threshold[:, None]).astype(np.float32)
    run = sliding_window_view(np.concatenate([already, p], 1), sustain, axis=1).min(-1)  # weakest step in each run
    return np.stack([run[:, : h * STEPS_PER_HOUR].max(1) for h in HORIZONS_H], 1)


def threshold_for(metric: str, observed: np.ndarray) -> float | None:
    """The breach line for one series, or None when the metric has no breach definition or no usable line."""
    rule = BREACHES.get(metric)
    if rule is None:
        return None
    if rule.kind == "static":
        return rule.level
    values = observed[~np.isnan(observed)]
    line = float(np.quantile(values, rule.level))
    exceedance = float((values >= line).mean())
    # A flat or step-like series puts its percentile on a value it sits at
    # most of the time: not a breach line.
    return line if line > 0 and MIN_EXCEEDANCE <= exceedance <= MAX_EXCEEDANCE else None


def breached_since(values: np.ndarray, index: pd.DatetimeIndex, line: float, sustain: int) -> pd.Timestamp | None:
    """
    When the series' current sustained breach began: the first bucket of the run, ending at the newest
    reading, that is at or over the line, if it is `sustain` buckets or more. A missing reading ends the run.
    The onset the backtest uses (ml/forecasting/backtest_breaches.py), so live lead times compare with it.
    """
    under = np.flatnonzero(~(values >= line))  # NaN is not >= line
    start = under[-1] + 1 if len(under) else 0
    return index[start] if len(values) - start >= sustain else None


def forecast_all(history: History, forecast_fn) -> dict[str, dict[str, dict]]:
    """
    host -> metric -> {"threshold", "breach", "forecast_breach", "recurrence", "recent_over", "breached_since", "q"}:
    the forecast deciles (FORECAST_STEPS, 9) and, where the metric has a breach line, the line, its chance per
    horizon and since when the series has been in a sustained breach (else None). `forecast_breach` is the chance
    from the forecast alone; for Avg Wait and Avg Queue `recurrence` is the table's chance for `recent_over`
    readings at or over the line and `breach`, the one served, is the larger of the two. Every other metric has
    `recurrence` None and `breach` is `forecast_breach`. Only series with at least
    MIN_HISTORY readings. forecast_fn: (n, T) -> (n, FORECAST_STEPS, 9).
    """
    frame = history.frame
    if len(frame) < MIN_HISTORY:
        return {}
    ok = frame.notna().sum().to_numpy() >= MIN_HISTORY
    if not ok.any():
        return {}
    series = [col for col, keep in zip(frame.columns, ok) if keep]
    observed = frame[series].to_numpy(np.float32).T  # (n, T)
    # Gaps filled forward from earlier readings only; a leading gap takes the
    # window's first reading, as in the notebook.
    filled = frame[series].ffill().bfill().to_numpy(np.float32).T
    q = np.sort(forecast_fn(filled), axis=-1)

    out: dict[str, dict[str, dict]] = {}
    for i, (host, metric) in enumerate(series):
        line = threshold_for(metric, observed[i])
        breach = forecast_breach = table = count = since = None
        if line is not None:
            since = breached_since(observed[i], frame.index, line, BREACHES[metric].sustain)
            k = BREACHES[metric].sustain
            recent = observed[i, len(frame) - (k - 1) :][None] if k > 1 else np.empty((1, 0), np.float32)
            scores = breach_scores(q[i : i + 1], recent, np.array([line], np.float32), k)[0]
            forecast_breach = dict(zip(HORIZONS_H, scores.tolist()))
            count = recent_over(observed[i], line)
            table = recurrence_chance(metric, count)
            breach = forecast_breach if table is None else {h: max(p, table[h]) for h, p in forecast_breach.items()}
        out.setdefault(host, {})[metric] = {
            "threshold": line,
            "breach": breach,
            "forecast_breach": forecast_breach,
            "recurrence": table,
            "recent_over": count,
            "breached_since": since,
            "q": q[i],
        }
    return out


def report(forecasts: dict[str, dict[str, dict]], origin: pd.Timestamp, horizon_h: int, flag_at: float) -> list[dict]:
    """
    The service's output, as the judge serves it: per host, each metric's forecast and its breach
    chances together, and the host's overall call. origin is the newest bucket the forecast starts after.
    """
    times = [(origin + pd.Timedelta(minutes=15 * (i + 1))).isoformat() for i in range(FORECAST_STEPS)]
    scores = host_scores(forecasts, horizon_h)
    hosts = []
    for host in sorted(forecasts):
        top, driving = scores.get(host, (None, []))
        metrics = []
        for metric, f in sorted(forecasts[host].items()):
            q = f["q"]
            metrics.append(
                {
                    "metric": metric,
                    "threshold": f["threshold"],
                    # 15-minute buckets in a row over the line that make a breach; None without a line.
                    "sustain": None if f["threshold"] is None else BREACHES[metric].sustain,
                    "breach": None if f["breach"] is None else {f"{h}h": round(p, 4) for h, p in f["breach"].items()},
                    # How many of the last 16 readings are at or over the line (Avg Wait and Avg Queue; else None),
                    # and which source the served chance at horizon_h comes from.
                    "recent_over": f["recent_over"] if f["recurrence"] is not None else None,
                    "basis": _basis(f, horizon_h),
                    "breached_since": None if f["breached_since"] is None else f["breached_since"].isoformat(),
                    "forecast": [
                        {
                            "time": t,
                            "p10": round(float(q[s, 0]), 4),
                            "p50": round(float(q[s, 4]), 4),
                            "p90": round(float(q[s, 8]), 4),
                        }
                        for s, t in enumerate(times)
                    ],
                }
            )
        hosts.append(
            {
                "host": host,
                "will_breach": top is not None and top >= flag_at,
                "breach_score": None if top is None else round(top, 4),
                "breaching_metrics": driving if top is not None and top >= flag_at else [],
                "metrics": metrics,
            }
        )
    return hosts


def _basis(f: dict, horizon_h: int) -> str | None:
    """Where the served chance comes from: the recurrence table when it is at least the forecast's, else the forecast."""
    if f["breach"] is None:
        return None
    table = f["recurrence"]
    return "recurrence" if table is not None and table[horizon_h] >= f["forecast_breach"][horizon_h] else "forecast"


def host_scores(
    forecasts: dict[str, dict[str, dict]], horizon_h: int, key: str = "breach"
) -> dict[str, tuple[float, list[str]]]:
    """
    host -> (its highest breach chance at horizon_h across metrics, the metrics at that level or above 0.5).
    `key` names the chances read: "breach" is what is served, "forecast_breach" is the forecast's own, which is
    what alerts to the judge use so that a count-based warning never sends a verdict.
    """
    out = {}
    for host, metrics in forecasts.items():
        chances = {m: f[key][horizon_h] for m, f in metrics.items() if f[key] is not None}
        if chances:
            top = max(chances.values())
            out[host] = (top, sorted(m for m, p in chances.items() if p >= min(top, 0.5)))
    return out


def alerts(scores: dict[str, float], active: set[str], flag_at: float) -> tuple[list[str], set[str]]:
    """
    Hosts to send to the judge now, and the hosts over the line. A host is sent
    once when it crosses flag_at, then not again until it has dropped back below.
    """
    over = {host for host, score in scores.items() if score >= flag_at}
    return sorted(over - active), over


def readable(value: float) -> str:
    """A reading for people, never 1.2e+05: whole and thousands-separated from 100 up, three significant figures below."""
    if value == 0 or abs(value) >= 100:
        return f"{value:,.0f}"
    text = f"{value:,.{min(4, 2 - math.floor(math.log10(abs(value))))}f}"
    return text.rstrip("0").rstrip(".")
