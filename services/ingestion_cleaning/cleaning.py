"""Cleaning helpers for the ingestion container.

Kept out of app.py so they can be imported without the FastAPI app and
its Service Bus and blob storage clients.
"""

import re
from pathlib import Path

import pandas as pd

"""Clean a telemetry CSV into one canonical 15-minute CSV."""
FREQUENCY = "15min"
SUPPORTED_METRICS = {
    "Avg Queue",
    "Avg Wait",
    "Avg_CPU",
    "BandwPct",
    "LoadAvg",
    "Req/S",
    "Write/S",
    "memFreeGB",
    "memTotalGB",
    "memUsedGB",
    "pgSwapOutGB",
}
METRIC_HOST = re.compile(r"^(?P<metric>[^:]+):\s*(?P<host>[^:]+)$")


def clean_frame(raw: pd.DataFrame) -> pd.DataFrame:
    """Clean one Splunk-shaped telemetry frame."""
    if "_time" not in raw.columns:
        raise ValueError("Input CSV must contain '_time'")

    raw["_time"] = pd.to_datetime(raw["_time"], errors="coerce", utc=True)
    raw = raw.dropna(subset=["_time"])

    long = raw.melt("_time", var_name="metric_host", value_name="value")
    names = long["metric_host"].str.extract(METRIC_HOST)
    long["metric_name"] = names["metric"]
    long["host_id"] = names["host"]
    long["value"] = pd.to_numeric(long["value"], errors="coerce")

    valid = long[long["metric_name"].isin(SUPPORTED_METRICS) & long["host_id"].notna() & long["value"].notna()].copy()
    if valid.empty:
        raise ValueError("Input CSV contains no valid telemetry values")

    valid["event_time"] = valid["_time"].dt.floor(FREQUENCY)
    cleaned = (
        valid.groupby(["event_time", "host_id", "metric_name"], as_index=False)["value"]
        .mean()
        .sort_values(["event_time", "host_id", "metric_name"])
    )

    used = cleaned[cleaned["metric_name"] == "memUsedGB"]
    total = cleaned[cleaned["metric_name"] == "memTotalGB"]
    memory = used.merge(
        total,
        on=["event_time", "host_id"],
        suffixes=("_used", "_total"),
    )
    memory = memory[memory["value_total"] > 0]
    if not memory.empty:
        memory["metric_name"] = "memUsedPct"
        memory["value"] = memory["value_used"] / memory["value_total"] * 100
        cleaned = pd.concat(
            [cleaned, memory[["event_time", "host_id", "metric_name", "value"]]],
            ignore_index=True,
        ).sort_values(["event_time", "host_id", "metric_name"])

    return cleaned


def save_cleaned(cleaned: pd.DataFrame, output_path: str | Path) -> None:
    """Save cleaned telemetry as CSV."""
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    cleaned.to_csv(output, index=False)


def clean_csv(raw_data: pd.DataFrame, output_path: str | Path) -> pd.DataFrame:
    """Load a Splunk export, clean it, and save the result."""
    cleaned = clean_frame(raw_data)
    save_cleaned(cleaned, output_path)
    return cleaned
