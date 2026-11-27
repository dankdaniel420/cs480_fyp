# Forecasting service

Chronos-2 (`amazon/chronos-2`, 120M parameters, CPU only) on every metric of
every host. It runs in parallel with `detection` and `prediction`: all three
receive every cleaned batch from the Service Bus topic `anomaly-events`, each
on its own subscription (`forecasting` here). A message carries only the
batch's blob name; the service downloads the batch from the `data-archive`
container.

```mermaid
flowchart LR
  sb{{"anomaly-events / forecasting"}} --> fc["forecasting"]
  fc -->|"POST /forecasts: every host, every batch"| judge
  fc -->|"POST /submit: hosts likely to breach"| judge
  judge -->|"/api/judge/forecasts"| ui["Metrics page"]
```

Everything goes downstream to the judge. The frontend never calls this service.

## What it does per batch

1. Adds the batch's readings to a rolling per-(host, metric) history: the last
   28 days on the 15-minute grid.
2. For every series with at least a day of history, forecasts the next 12 hours
   as 9 deciles.
3. For the metrics the pipeline defines a breach on, turns the forecast into
   the chance of a **sustained breach** within 1, 4 and 12 hours. The scoring
   is `ml/forecasting/breach_forecast.ipynb`'s, unchanged, in `forecast.py`.
   The breach definitions are the risk model's
   (`gradient_boosted_risk.config.THRESHOLDS`):

   | Metric | Line | Sustained for |
   |---|---|---|
   | `Avg_CPU` | 80% | 30 min |
   | `LoadAvg` | the host's own 99th percentile | 30 min |
   | `Avg Queue` | the host's own 99th percentile | 30 min |
   | `Avg Wait` | the host's own 99th percentile | one 15-min bucket |
   | `pgSwapOutGB` | the host's own 99th percentile | 30 min |

   The percentile is taken over the history this service holds. A series that
   sits on its percentile most of the time (a flat line) gets no line. Memory,
   bandwidth and request metrics have no breach definition there (memory is
   reported in whole GB, so its percentile is degenerate): they are forecast
   without one.
4. Sends the whole report to the judge's `POST /forecasts`: per host, each
   metric's forecast (10th / 50th / 90th percentile per step), breach line and
   breach chances, plus the host's call (`will_breach`, `breach_score`,
   `breaching_metrics`). The judge holds each host's newest and serves it to
   the frontend. One try: if it fails, the next batch replaces it anyway.
   Storing every forecast is a future feature.
5. Sends a host to the judge's `POST /submit` (`source_service: forecasting`)
   when its highest `ALERT_HORIZON_H` breach chance reaches `FLAG_SCORE`, once
   per episode: not again until it drops back below.

## How well it flags breaches ahead of time

The service's own code and model, run over the whole 3-month export with 28
days of history at each point. A breach is a new sustained run over the line,
and "flagged" means the 4 h chance was at least 0.5.

| Metric | Breaches tested | Flagged at some point in the 3 h before | 15 min before | 1 h before | 3 h before |
|---|---|---|---|---|---|
| `Avg_CPU` | 40 | 72% | 65% | 72% | 72% |
| `LoadAvg` | 40 | 52% | 30% | 35% | 48% |
| `Avg Queue` | 29 | 0% | 0% | 0% | 0% |
| `Avg Wait` | 40 | 0% | 0% | 0% | 0% |
| `pgSwapOutGB` | 0 | none after day 28 | | | |

Quiet moments flagged anyway: 1 of 150 random host moments (0.7%).

The table above is the forecast alone. Queue and wait breaches are short
spikes: the forecast's upper decile rarely reaches a host's 99th percentile, so
its chance for them stays under 0.5. What is predictable about them is that
they repeat, so for `Avg Wait` and `Avg Queue` the chance served is the larger
of the forecast's and a table of how often a breach followed, by how many of
the last 16 readings (4 h) were at or over the line (`forecast.RECURRENCE`,
fitted on the first half of the export, no model). The flag level stays 0.5: a
host is warned of from a count of 3 for wait and 5 for queue. Only repeats are
warned of; a first spike is not. Such a warning is shown and recorded, but sends
no verdict to the judge, so it opens no incident. `Avg_CPU`, `LoadAvg` and
`pgSwapOutGB` are computed as before.

Test half of the export (2026-07-05 to 2026-08-11), the count rule at every
15-minute origin, scored as the judge scores warnings:

| Metric | Breaches | Warned of | 1 h or more ahead | Warnings with no breach |
|---|---|---|---|---|
| `Avg Wait` | 928 | 157 (16.9%) | 60 (6.5%) | 12 of 169 (7.1%) |
| `Avg Queue` | 207 | 101 (48.8%) | 48 (23.2%) | 31 of 141 (22.0%) |

Two thirds of wait breaches (66.9%) and a fifth of queue breaches (20.3%) have no
reading over the line in the 4 h before, so nothing here sees them coming.
Reproduce, and check the table the service holds against the one the script
fits (it fails if they differ), from the repo root with the export in place:

    python ml/forecasting/backtest_recurrence.py data/raw/telemetry.csv

On this repo's dev machine (12-core Ryzen, no GPU), forecasting all 288
series of the replay's 24 hosts with 28 days of history takes about 24 s per
batch. Peak memory is about 3 GB.

## Endpoints

| Method | Path | Notes |
|---|---|---|
| `GET` | `/health` | `servicebus_connected`, `model_loaded`, `hosts`, `series`, `history_hours`, `last_batch`, `last_forecast_seconds`, `flagged` |

Forecasts are read from the judge (`GET /forecasts?host=&limit=`), not here.

## Environment

| Var | Default | Notes |
|---|---|---|
| `SERVICEBUS_CONN_STR` | — | required; listen rights on the namespace (the emulator's string locally) |
| `SERVICEBUS_TOPIC` | `anomaly-events` | |
| `SERVICEBUS_SUBSCRIPTION` | — | required, `forecasting` |
| `AZURE_STORAGE_CONNECTION_STRING` | — | required, to download each batch the message points at |
| `JUDGE_URL` | — | required, the judge's `/submit` |
| `JUDGE_FORECASTS_URL` | — | required, the judge's `/forecasts` |
| `ALERT_HORIZON_H` | `4` | the horizon `will_breach` and alerts use: 1, 4 or 12 |
| `FLAG_SCORE` | `0.5` | the breach chance at which a host is called and sent to the judge |
| `MODEL_ID` / `MODEL_REVISION` | set in the image | the weights are baked in at build time, pinned to a revision |

## Tests

```bash
pytest services/forecasting                  # the scoring and report, with a stand-in model
pytest tests/e2e/test_forecasting_e2e.py     # the real stack, see tests/e2e/conftest.py
```

History and alert state are in memory: a restart rebuilds them from the
batches that follow.
