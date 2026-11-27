"""
Demo incident injection (SCRUM-226): a spike on one host, delivered as its own
file through the real pipeline.

An injection is the target host's newest replayed row with the scenario's
metrics raised to `lo + severity * span` of that host's own replayed range.
TranAD scales every metric to the host's range and averages its score over
all of them, so an absolute value (CPU = 100%) is never flagged, and a spike
must be sized against the host itself (planning/spec/anomaly-simulator.md).

The file is named `inject-<id>.csv`. Ingestion archives it as
`<timestamp>/inject-<id>.csv` and that blob name is the batch id every model
sends to the judge as its source_id, so `INJECT_MARKER in name` marks
everything an injection caused. The replay slice for the same bucket is never
touched: the injection is a later batch for that bucket, which detection,
forecasting and the data service all let override the earlier one.
"""

import csv
import io
import math

INJECT_MARKER = "inject-"

# name -> (metrics raised, severity in host spans, metrics dropped to the host's low).
# Each scenario raises only its own cause's metrics: the RCA names the cause from the
# first metric TranAD lists, so a batch load that also raised the disk queue was
# explained as disk I/O about a third of the time.
# Measured 2026-11-12 on the committed tranad.pt, replaying the real export
# (6 points x 24 hosts, n = 136 each, hosts already over the line left out), with the
# cause the RCA template picks from detection's detail:
#   batch-load       x8: flagged 91%, confirmed 84%, all cpu_saturation
#   io-contention    x3: flagged 98%, confirmed 90%, all disk_io
#   memory-pressure  x4: flagged 91%, confirmed 87%, all memory_pressure
# CPU and load alone at x4 were 84% / 74%. Re-measure if tranad.pt is retrained.
SCENARIOS: dict[str, tuple[tuple[str, ...], float, tuple[str, ...]]] = {
    "batch-load": (("Avg_CPU", "LoadAvg"), 8.0, ()),
    "io-contention": (("Avg Queue", "Avg Wait", "Write/S", "BandwPct"), 3.0, ()),
    "memory-pressure": (("memUsedGB", "pgSwapOutGB"), 4.0, ("memFreeGB",)),
}
PERCENT_METRICS = {"Avg_CPU", "BandwPct"}


def _value(cell: str) -> float | None:
    try:
        value = float(cell)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def hosts(header: str) -> set[str]:
    """Every host with a column in the replay."""
    return {name.split(":", 1)[1].strip() for name in next(csv.reader([header])) if ":" in name}


def build(header: str, history: list[str], host: str, scenario: str) -> tuple[str, dict[str, float], list[str]]:
    """
    The injection file's CSV text for `host`, from the replayed rows so far
    (`history`, newest last), and what was set: (csv, metric -> value, clipped metrics).
    Raises ValueError when the host has no readings to size the spike from.
    """
    raised, severity, dropped = SCENARIOS[scenario]
    names = next(csv.reader([header]))
    split = {i: [part.strip() for part in name.split(":", 1)] for i, name in enumerate(names) if ":" in name}
    columns = {i: metric for i, (metric, owner) in split.items() if owner == host}
    rows = list(csv.reader(history))

    lo: dict[str, float] = {}
    hi: dict[str, float] = {}
    for row in rows:
        for i, metric in columns.items():
            value = _value(row[i]) if i < len(row) else None
            if value is not None:
                lo[metric], hi[metric] = min(lo.get(metric, value), value), max(hi.get(metric, value), value)

    newest = rows[-1]
    values: dict[str, float] = {}
    clipped: list[str] = []
    for metric in raised:
        if metric not in lo:
            continue
        value = lo[metric] + severity * (hi[metric] - lo[metric])
        if metric in PERCENT_METRICS and value > 100:
            value = 100.0
            clipped.append(metric)
        values[metric] = round(value, 4)
    for metric in dropped:
        if metric in lo:
            values[metric] = lo[metric]
    if not values:
        raise ValueError(f"{host} has no readings for {scenario} yet")

    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow([names[0], *(names[i] for i in columns)])
    writer.writerow([newest[0], *(values.get(metric, newest[i] if i < len(newest) else "") for i, metric in columns.items())])
    return out.getvalue(), values, clipped
