"""Score only newly ingested rows, gated on per-host warm-up."""

from __future__ import annotations

import pandas as pd
from forecasting import score_frame


def score_new(store, bundle: dict, new_keys: set[tuple[pd.Timestamp, str]]) -> pd.DataFrame:
    """Score new (time, host) rows for hosts that have enough warm-up history.

    ``store`` is the ``StateStore`` that just ingested the batch; ``new_keys`` is
    the set of (timestamp, host) rows that batch added. Only those rows are
    returned, and only for hosts whose buffer has reached the warm-up threshold.
    """
    # Nothing to do if the batch added no genuinely new rows.
    if not new_keys:
        return pd.DataFrame()

    # Warm-up gate: hosts still under 24h of history are buffered but not scored.
    ready_hosts = {host for host in store.hosts if store.ready(host)}
    host_df = store.to_host_df()
    if host_df.empty:
        return pd.DataFrame()

    # Score the whole buffer (cheap at this scale) so trailing rolling features
    # are computed correctly, then keep only the new rows for ready hosts.
    scored = score_frame(bundle, host_df)
    keys = set(new_keys)
    kept = []
    for _, row in scored.iterrows():
        if row["host"] in ready_hosts and (row["_time"], row["host"]) in keys:
            kept.append(row)
    if not kept:
        return pd.DataFrame()
    return pd.DataFrame(kept)
