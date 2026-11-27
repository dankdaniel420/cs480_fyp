# Linking Ingestion & Cleaning to the Critical-State Forecaster

Status: **implemented; unit, parity and end-to-end tested against the committed
bundle; not yet run on a live replay with cron**

## Goal

Wire the `ingestion_cleaning` service to the trained critical-state forecaster so that:

1. cleaned telemetry flows to the model,
2. the model scores **only new** data,
3. flagged hosts are submitted to the judge service.

We deliberately use the **frozen May–Aug weights** — no online retraining.

## Decisions locked in during design

| Decision | Choice |
|---|---|
| Inference model | `ml/hist/critical_state_forecaster.joblib` (HistGradientBoosting, winning config) |
| Warm-up | Models emit **nothing** until a host has ≥24h (96 × 15-min rows) of history |
| Grid continuity | Each host is reindexed onto the continuous 15-min grid (NaN for missing slots) |
| Gaps / stale values | Not handled beyond grid padding |
| New hosts | Scored with the bundle's `global` context; `cpu_cores` falls back to the median of the known hosts |
| Retraining | Out of scope for this change |
| Detection service | Left as the existing stub (out of scope) |

## Data requirement (for a 60-minute forecast)

With the deployed config (`calendar`, `capacity`, `lags`, normalization `none`), the
binding constraint is the **96-row (24h) rolling window**. A host needs 96
consecutive 15-minute rows immediately before the timestamp being scored. The
60-minute window is the prediction *target*, not an input — no future data is needed.

## What was built

### One pipeline: `ml/hist-grad-classifier/forecasting.py`

The service does not copy the training code. It imports `forecasting.py` itself
(the prediction image ships it as the top-level `forecasting` module), so
labelling, features and scoring can't drift from what the bundle was trained with.

- `score_frame(bundle, host_df)` — the scoring loop, moved out of `predict.py`'s
  `main()`: per-horizon probabilities, 0/1 predictions and reasons. `predict.py`
  and the service both call it.
- `add_threshold_labels` resolves each host's rule context through
  `_context_for_host`, so a host unknown to the bundle no longer crashes with
  `KeyError: 'cpu_cores'`. `fit_threshold_context` now also writes `cpu_cores`
  into the `global` context, so newly trained bundles carry it directly.

### New: `shared/forecaster/` package

The streaming side of inference, used only by the prediction service.

- **`bundle.py`** — `load_bundle(path)`: loads and sanity-checks
  `critical_state_forecaster.joblib`.

- **`state.py`** — `StateStore`
  - Pivots cleaned long-format batches into per-host wide frames.
  - Reindexes each host onto the 15-min grid (NaN for missing slots, no pre-ffill).
  - Tracks new `(time, host)` keys per ingest.
  - Warm-up gate: `ready(host)` = buffer ≥ 96 rows.
  - CSV persistence (`save` / `load`) for restart recovery.

- **`scorer.py`** — `score_new(store, bundle, new_keys)`
  - Scores only newly ingested rows, for warmed-up hosts only.

- **`tests/`** — 12 tests covering pivot, warm-up gating, new-key tracking, grid
  padding, persistence roundtrip, scoring columns, a host unknown to the bundle,
  and a smoke test that loads and scores with the committed bundle.

### Changed: prediction service (`services/prediction/`)

- `app.py` — consumes `prediction.q`, buffers into `StateStore`, scores new rows,
  and POSTs flags to the judge:
  ```json
  {
    "host": "...",
    "source_service": "prediction",
    "source_id": "<batch_id>:<host>:<horizon>m",
    "score": "<critical_probability_60m>",
    "detail": "<predicted_reasons_60m>"
  }
  ```
  - Flags on the 60-minute signal (`FLAG_HORIZON`, default `60`), and only each
    host's **newest** scored row per batch. A first batch replays days of
    history; the older rows are not sent.
  - Buffering and scoring run on a worker thread (`asyncio.to_thread`) and the
    judge POST goes through `httpx.AsyncClient`, so the RabbitMQ connection stays
    responsive while a batch is scored.
  - With no bundle at `MODEL_PATH`, the service stays up and drops batches
    unscored.
- `/health` exposes `model_loaded` and per-host `buffered_rows` and `ready`.
- `requirements.txt` — pinned `scikit-learn==1.8.0`, `pandas==3.0.0`,
  `numpy==2.4.2`, `joblib==1.5.3`, the versions the committed bundle was pickled
  with. It loads under these without an `InconsistentVersionWarning`; scikit-learn
  1.9 can't unpickle it at all (`No module named '_loss'`), even though
  `ml/hist-grad-classifier/requirements-experiments.txt` lists 1.9.1. Move the
  pins only together with a retrain.
- Dockerfile copies `shared/forecaster` and `ml/hist-grad-classifier/forecasting.py`.

### Unchanged: ingestion service

`ingestion_cleaning` already publishes each cleaned batch to the RabbitMQ fanout
after archiving it. Its compose environment now uses the names the code reads
(`INCOMING_SERVICE_URL`, `AZURE_STORAGE_CONNECTION_STRING`), and the unused
`DETECTION_URL` / `PREDICTION_URL` are gone.

### Changed: wiring

- `docker-compose.yml` — prediction mounts `./ml/hist:/app/models:ro`, gets a
  `prediction_state` volume, and `depends_on` judge.
- `.gitignore` — `*.joblib` is no longer ignored; the hist, lightgbm and xgboost
  bundles are committed under `ml/<family>/`.
- `pyproject.toml` — added `shared/forecaster/tests` to testpaths.
- `.github/workflows/prediction.yml` — lint, unit tests, and an e2e job that
  brings up the stack and runs `tests/e2e/test_prediction_e2e.py`.

## Message contract

- **Body**: cleaned long-format CSV — `event_time, host_id, metric_name, value`
  (the output of `clean_frame`).
- **Header**: `batch_id` (the archived blob name, `<timestamp>/<file>.csv`).

## Verification done

- `ruff check` + `ruff format --check` — clean.
- `pytest shared/forecaster/tests` — **12 passed**, including the real-bundle smoke.
- **Parity** — `score_frame` and `predict.py` output are identical before and
  after the scoring loop moved into `forecasting.py`. Earlier, against the real
  bundle and a `may_aug.csv` slice, the service matched `predict.py`: **400 rows
  × 59 columns bit-identical**.
- **End to end** (`tests/e2e/test_prediction_e2e.py`, committed bundle) — a
  100-row CSV of two hosts unknown to the bundle goes incoming → ingestion →
  RabbitMQ → prediction. Both warm up; the judge records exactly one flag, for
  the overloaded host's newest row, and none for the idle one.

## Not yet done

- A live replay (`data/raw/telemetry.csv` with cron) watched end to end.

## Running it

```bash
docker compose up -d --build azurite incoming ingestion_cleaning judge prediction
pytest -q tests/e2e/test_prediction_e2e.py
curl http://localhost:8013/health
docker compose down -v
```
