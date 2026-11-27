# Monitoring service

This service tracks how the prediction model (the MoE PyOD model from
`ml/pyod/All_hosts_semisupervised_v2.ipynb`) performs over time, and lets an
admin retrain it and promote the new version.

```
ingestion_cleaning ─ data-archive (blob) ─────────────────────────┐ truth
        │ anomaly-events                                          ▼
        └──────────▶ prediction ─ predictions (blob + topic) ─▶ monitoring ─ Postgres
                         ▲                                        │ retrain / promote
                         └──────── models/moe/current.json ◀──────┘
```

## Where the data comes from

- **Predictions.** The prediction service scores every new 15-minute bucket per
  host, whether it flags it or not. It writes the batch as a CSV to the
  `predictions` container and publishes a claim check to the `predictions`
  topic. This service consumes the `monitoring` subscription and stores each
  row in `predictions(time, host, model_version, cpu, iowait, load, swap,
  flagged, score)`. A redelivered batch is stored only once.
- **Truth.** The cleaned archive (`data-archive`, written by
  `ingestion_cleaning`) is read back. `moe.status` applies the notebook's rules
  to each bucket:
  - CPU above 90 % over 2 buckets
  - Avg Wait above 30 over 2 buckets
  - load per core above 2
  - swap rising 2 buckets running

  A bucket is critical if any rule holds.

## Evaluation: `GET /performance?version=`

The version defaults to the one the prediction service is serving.

- **Windows:** the last 24 hours, 7 days and 30 days. Each window ends at the
  newest clean bucket, not the wall clock, because the feed is a replay.
- **Scores:** TP / FP / FN / TN, precision, recall, F1 and the false-positive
  rate (FP ÷ (FP + TN)), pooled across hosts. A ratio that can't be computed is
  `null`.
- **Breakdowns:** each expert is scored against its own rule (`experts`), with a
  per-host table for the last 7 days and a `daily` series for the trend chart.
- **`retrain.recommended`** is set, with reasons, when any of these hold:
  - 7-day F1 falls more than `MONITORING_DRIFT_F1_DROP` (0.10) below the 30-day F1
  - 7-day FPR is above `MONITORING_MAX_FPR` (0.05, the UBS target)
  - 7-day recall is below `MONITORING_MIN_RECALL` (0.80)

The committed bundle was trained on May–July, and the replay feeds May–August.
Until the replay reaches August, its scores are measured on data the model was
trained on.

## Retraining and promotion (needs `models:retrain`, admins)

1. `POST /models/retrain` returns 202 and trains a candidate on a background
   thread using `moe.train` (the notebook's pipeline).
   - Training data is the `MONITORING_TRAIN_DAYS` (90) of clean data before the
     holdout, with critical buckets masked out.
   - The candidate and the current model are then scored on the holdout, the
     last `MONITORING_HOLDOUT_DAYS` (7).
   - The candidate is saved to `models/moe/<version>.joblib`.
   - Only one retrain runs at a time. A second request gets 409.
2. `GET /models` lists the versions, each with both sets of holdout scores, the
   gate's `verdict` (`better`, `worse` or `mixed`) and its `reasons`.
3. `POST /models/{version}/promote` writes `models/moe/current.json`. The
   prediction service loads that model on its next batch, and the version it
   replaces is marked `retired`. The body is `{"reason": "..."}`, optional:
   - A candidate the gate calls **worse** is refused with 409 and its reasons
     unless the reason has at least 10 characters (at most 500).
   - The reason is stored in `model_versions.promote_reason`, and the gateway
     writes it into the `model.promote` audit entry.

The gate (`evaluate.promote_verdict`) is **worse** when holdout F1 is lower by
more than 0.005, or the false-positive rate is over `MONITORING_MAX_FPR` and
above the current model's, or the candidate flags fewer of the incidents
operators called real than the current model does. It is **better** when none of
that holds, the false-positive rate does not rise and it flags no more of the
incidents called false alarms. Anything else, or an undefined rate, is
**mixed**. Without a label check (judge unreachable, nothing labelled) the label
lines are skipped.

The gateway exposes these under `/api/monitoring/*`. Reading needs
`models:view`. The two write routes also check the user's token again here.

## The label check: `GET /performance/labelled`

Operators label incidents on the judge. This service reads them (`GET /labels`,
read only, 5 s timeout, one try) from `JUDGE_URL` and scores a model on the
readings from one bucket before each incident's data-time span to one after.
The model *flags* the incident when any of those buckets is flagged.

- Counts: `real`, `real_flagged`, `false_alarm`, `false_flagged`, `skipped` (no
  data time, an unknown host, or outside the kept data).
- Only what a person labelled is counted. A false alarm is never inferred.
- Labels check a model; they do not train it.
- A retrain stores the check for the candidate and the current model as
  `holdout.labelled`. With `JUDGE_URL` unset or the judge down it stores
  `null` and the retrain still finishes.
- `GET /performance/labelled` is the serving model's check, rescored only when
  new clean data or a changed set of labels arrives. With the judge unreadable
  it returns `{"available": false}`.

## Run it

```sh
docker compose up -d --build azurite incoming ingestion_cleaning judge prediction monitoring
cd services/monitoring && pytest          # TEST_DATABASE_URL=… also runs the Postgres tests
```
