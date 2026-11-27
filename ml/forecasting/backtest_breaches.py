"""
Which real breaches does Chronos-2 see coming, and how early? Runs inside the
forecasting image, with the service's own breach rules and scoring (forecast.py).

For every breach onset in the replay export (the first bucket of a sustained run
over the line, after a quiet stretch), forecast from each of the LOOKBACK buckets
before it and record the 4-hour breach chance, as the service alerts on.
"""

import json
import os
import sys
import time

import numpy as np
import pandas as pd

sys.path[:0] = ["/fc", "/ing"]
import forecast as F  # noqa: E402
from cleaning import clean_frame  # noqa: E402

LOOKBACK = 16  # 4 h of origins before each onset
QUIET = 48  # 12 h with no breach on that series before the onset
HORIZON_H, FLAG = 4, 0.5  # the service's ALERT_HORIZON_H and FLAG_SCORE
H = F.HORIZONS_H.index(HORIZON_H)

raw = pd.read_csv("/raw/telemetry.csv")
long = clean_frame(raw)
long["event_time"] = pd.to_datetime(long["event_time"], utc=True)
wide = long.pivot_table(index="event_time", columns=["host_id", "metric_name"], values="value", aggfunc="mean")
wide = wide.asfreq(F.FREQ)
print(f"{len(wide)} buckets, {wide.index[0]} .. {wide.index[-1]}", flush=True)


def load():
    import torch
    from chronos import Chronos2Pipeline
    from huggingface_hub import snapshot_download

    pipe = Chronos2Pipeline.from_pretrained(
        snapshot_download(os.getenv("MODEL_ID", "amazon/chronos-2"), revision=os.getenv("MODEL_REVISION")), device_map="cpu"
    )

    def fn(contexts):
        q, _ = pipe.predict_quantiles(
            contexts[:, None, :], prediction_length=F.FORECAST_STEPS, quantile_levels=F.DECILES, batch_size=256
        )
        return torch.stack(q)[:, 0].float().numpy()

    return fn


forecast_fn = load()
results = []
start = F.CONTEXT  # the service sees the 28-day seed first
t0 = time.time()
for (host, metric), col in wide.items():
    rule = F.BREACHES.get(metric)
    if rule is None:
        continue
    values = col.to_numpy(np.float32)
    k = rule.sustain
    for t in range(start + LOOKBACK, len(values) - k):
        window = values[t - F.CONTEXT : t]
        line = F.threshold_for(metric, window)
        if line is None:
            continue
        over = values >= line
        run_here = over[t : t + k].all()
        if not run_here or over[t - 1]:
            continue
        # quiet before: no sustained run in the previous QUIET buckets
        prev = over[t - QUIET : t]
        if any(prev[i : i + k].all() for i in range(len(prev) - k + 1)):
            continue
        origins = list(range(t - LOOKBACK, t))
        ctx = np.stack([pd.Series(values[o - F.CONTEXT : o]).ffill().bfill().to_numpy(np.float32) for o in origins])
        q = np.sort(forecast_fn(ctx), axis=-1)
        recent = np.stack([values[o - (k - 1) : o] if k > 1 else np.empty(0, np.float32) for o in origins])
        scores = F.breach_scores(q, recent, np.full(len(origins), line, np.float32), k)[:, H]
        flagged = scores >= FLAG
        # earliest origin from which the alert stayed on until the onset
        lead = 0
        for i in range(len(origins) - 1, -1, -1):
            if not flagged[i]:
                break
            lead = len(origins) - i
        results.append(
            {
                "host": host,
                "metric": metric,
                "onset": wide.index[t].isoformat(),
                "threshold": round(float(line), 4),
                "peak": round(float(np.nanmax(values[t : t + 8])), 4),
                "lead_buckets": lead,
                "first_flag_buckets": int(len(origins) - np.argmax(flagged)) if flagged.any() else 0,
                "scores": [round(float(s), 3) for s in scores],
            }
        )
        print(f"{host} {metric} {wide.index[t]} lead={lead / 4:.2f}h ({time.time() - t0:.0f}s)", flush=True)

json.dump(results, open("/out/backtest.json", "w"), indent=1)
n = len(results)
lead = [r["lead_buckets"] for r in results]
print(f"\n{n} breach onsets after the seed")
for hours in (0.25, 1, 2, 3):
    c = sum(1 for x in lead if x >= hours * 4)
    print(f"  alerted >= {hours:>4} h ahead and held: {c} ({c / max(n, 1):.0%})")
