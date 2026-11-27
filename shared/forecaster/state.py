"""Rolling per-host state buffer for streaming inference.

Keeps each host on a continuous 15-minute grid (NaN rows for missing slots, no
forward-fill here — the model pipeline ffill's and records missing indicators at
score time, matching training). The buffer is capped so memory stays bounded and
persisted as a long-format CSV for restart recovery.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from forecasting import REQUIRED_METRICS

GRID_FREQUENCY = "15min"


class StateStore:
    """A per-host rolling window of wide telemetry frames indexed by ``_time``."""

    def __init__(self, max_rows: int = 500, min_rows: int = 96) -> None:
        # Cap each host's buffer so memory stays bounded (~5 days at 15-min).
        self.max_rows = max_rows
        # Warm-up gate: a host must buffer this many grid rows before scoring
        # (96 rows x 15 minutes = 24 hours).
        self.min_rows = min_rows
        # host -> wide frame indexed by _time (columns = REQUIRED_METRICS).
        self.hosts: dict[str, pd.DataFrame] = {}

    def ready(self, host: str) -> bool:
        """Whether a host has enough buffered history to score reliably."""
        frame = self.hosts.get(host)
        return frame is not None and len(frame) >= self.min_rows

    def ingest_long(self, long_df: pd.DataFrame) -> set[tuple[pd.Timestamp, str]]:
        """Append a cleaned long-format batch and return new (time, host) keys.

        Expects columns ``event_time``, ``host_id``, ``metric_name``, ``value``
        (the output of ingestion_cleaning's ``clean_frame``). Only the
        ``REQUIRED_METRICS`` are retained.
        """
        # Validate the canonical long-format shape from ingestion's clean_frame.
        required_cols = {"event_time", "host_id", "metric_name", "value"}
        missing = sorted(required_cols - set(long_df.columns))
        if missing:
            raise ValueError(f"Cleaned batch is missing columns: {missing}")

        long_df = long_df.copy()
        long_df["event_time"] = pd.to_datetime(long_df["event_time"], errors="coerce", utc=True)
        long_df = long_df.dropna(subset=["event_time", "host_id"])
        long_df["value"] = pd.to_numeric(long_df["value"], errors="coerce")
        long_df = long_df.dropna(subset=["value"])

        # Pivot long -> wide: (time, host) become rows, metric names become columns.
        # aggfunc=mean dedupes any repeated (time, host, metric) observations.
        wide = (
            long_df.pivot_table(
                index=["event_time", "host_id"],
                columns="metric_name",
                values="value",
                aggfunc="mean",
            )
            .reset_index()
            .rename(columns={"event_time": "_time", "host_id": "host"})
        )
        # Add any required metric that was absent from this batch as all-NaN so
        # every frame has the full, fixed column set.
        for metric in REQUIRED_METRICS:
            if metric not in wide.columns:
                wide[metric] = np.nan
        wide = wide[["_time", "host"] + REQUIRED_METRICS]

        # Remember the newest timestamp already buffered per host, so we can
        # report exactly which incoming rows are genuinely new.
        old_max = {host: frame.index.max() for host, frame in self.hosts.items() if not frame.empty}
        new_keys: set[tuple[pd.Timestamp, str]] = set()

        for host, group in wide.groupby("host", sort=False):
            previous_max = old_max.get(host)
            for timestamp in group["_time"]:
                if previous_max is None or timestamp > previous_max:
                    new_keys.add((timestamp, host))

            # Merge into the existing buffer, keeping the latest duplicate.
            frame = group.set_index("_time")[REQUIRED_METRICS]
            existing = self.hosts.get(host)
            if existing is not None and not existing.empty:
                frame = pd.concat([existing, frame])
            frame = frame[~frame.index.duplicated(keep="last")].sort_index()
            if frame.index.tz is None:
                frame.index = frame.index.tz_localize("UTC")
            # Reindex onto a continuous 15-minute grid so rolling windows span
            # true calendar time, not just row position. Missing slots stay NaN
            # and are ffill'd (with missing indicators) at score time.
            if len(frame) > 1:
                grid = pd.date_range(frame.index.min(), frame.index.max(), freq=GRID_FREQUENCY, name="_time")
                frame = frame.reindex(grid)
            frame.columns.name = None
            self.hosts[host] = frame.tail(self.max_rows)

        return new_keys

    def to_host_df(self) -> pd.DataFrame:
        """Return all buffered hosts as one long frame (_time, host, metrics).

        This is the exact shape ``score_frame`` expects, mirroring what
        ``load_host_frames`` produces from a wide CSV.
        """
        frames = []
        for host, frame in self.hosts.items():
            if frame.empty:
                continue
            out = frame.reset_index()
            out["host"] = host
            frames.append(out)
        if not frames:
            return pd.DataFrame(columns=["_time", "host"] + REQUIRED_METRICS)
        return pd.concat(frames, ignore_index=True)

    def to_long(self) -> pd.DataFrame:
        """Flatten the buffer to long format for persistence.

        NaNs are preserved so the score-time missing indicators are reconstructed
        correctly after a restart.
        """
        rows = []
        for host, frame in self.hosts.items():
            if frame.empty:
                continue
            out = frame.reset_index().melt(id_vars="_time", var_name="metric", value_name="value")
            out["host"] = host
            rows.append(out)
        if not rows:
            return pd.DataFrame(columns=["_time", "host", "metric", "value"])
        return pd.concat(rows, ignore_index=True)

    def save(self, path: str | Path) -> None:
        """Persist the buffer as a long-format CSV."""
        output = Path(path)
        output.parent.mkdir(parents=True, exist_ok=True)
        self.to_long().to_csv(output, index=False)

    @classmethod
    def load(cls, path: str | Path, max_rows: int = 500, min_rows: int = 96) -> "StateStore":
        """Rebuild a store from a previously saved long-format CSV."""
        store = cls(max_rows=max_rows, min_rows=min_rows)
        source = Path(path)
        if not source.is_file():
            return store
        long_df = pd.read_csv(source)
        long_df["_time"] = pd.to_datetime(long_df["_time"], errors="coerce", utc=True)
        long_df = long_df.dropna(subset=["_time"])
        # Reverse of to_long: pivot each host back into a wide frame and drop
        # any metric we no longer track.
        for host, group in long_df.groupby("host", sort=False):
            frame = group.pivot(index="_time", columns="metric", values="value").reindex(columns=REQUIRED_METRICS)
            frame = frame[~frame.index.duplicated(keep="last")].sort_index()
            frame.columns.name = None
            store.hosts[host] = frame.tail(max_rows)
        return store
