# Data service

Host and metric data for the dashboard. Serves the cleaned batches
`ingestion_cleaning` archives to the `data-archive` blob container, and nothing
else: no generated data.

## Run locally

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --reload --port 8003
```

In Docker it is `data` on the compose network, published on `:8003`, and the
browser reaches it through the gateway at `/api/data/*`.

## Endpoints

| Method | Path | Notes |
|---|---|---|
| `GET` | `/health` | liveness: the process is up |
| `GET` | `/health/ready` | readiness: the ingestion source answers |
| `GET` | `/hosts` | `[{host, site, last_seen}]` |
| `GET` | `/metrics/latest` | newest bucket per host: `[{host, site, time, values}]` |
| `GET` | `/hosts/{host}/metrics` | `{host, site, metrics, points}`; 404 unknown host, 422 bad range or metric |
| `POST` | `/demo/reset` | hides demo injections (`inject-` blobs marked `demo_reset`) and re-reads the feed; `{hidden}` |

`/hosts/{host}/metrics` takes `since` / `until` (ISO-8601 **with** a timezone,
defaulting to the last 24 hours) and `metrics` (comma-separated
keys, default all). Each entry in `points` is one tidy panel row —
`{"_time": ..., "Avg_CPU": ..., ...}` — the same shape the ML pipeline's panel
and the dashboard chart use. A metric the feed did not carry for a bucket is
left out of that row. `retained_since` is the host's oldest bucket still in memory (null when it has none), so a caller can tell a
window that is too old from one that is merely quiet.

The range defaults to the window ending at the **newest ingested bucket**, not
the wall clock: the incoming service replays real exports, which sit in the
past.

## Schema

Hosts are named `<id>.<site>.domain.net` as in the UBS dataset, and `site` is
the second label. Metrics are the pipeline's own set
(`gradient_boosted_risk.config`): `Avg_CPU`, `LoadAvg`, `memUsedGB`,
`memFreeGB`, `memTotalGB`, `memUsedPct`, `pgSwapOutGB`, `Avg Queue`,
`Avg Wait`, `Req/S`, `Write/S`, `BandwPct`, on the cleaning service's
15-minute grid.

## Structure

```
app/
  main.py            # composition root: settings, logging, middleware, routing
  config.py          # environment settings, validated at import
  api/
    deps.py          # dependency providers (source)
    routes/          # health.py, hosts.py, metrics.py
  core/              # context.py, logging.py, errors.py, middleware.py
  domain/
    grid.py          # host naming
  sources/           # base.py (Protocol), blob.py
  schemas/           # pydantic request/response models
```

## Source

`BlobMetricsSource` (`app/sources/blob.py`) sits behind the `MetricsSource`
contract — `hosts()`, `latest_bucket()`, `series()`, `latest()`, `healthy()`.
Every `DATA_BLOB_REFRESH_SECONDS` it lists the container, downloads blobs it
has not seen, folds their long-format rows (`event_time, host_id, metric_name,
value`) into an in-memory panel, and drops buckets older than
`DATA_WINDOW_HOURS` behind the newest one. A missing container (before the
first ingest) is an empty estate, not an outage. A restart re-reads the
container.

## Errors

Every failure returns the same body as the judge service:

```json
{"error": {"code": "not_found", "message": "...", "request_id": "..."}}
```

`code` is one of `not_found`, `invalid_request`, `dependency_unavailable`,
`http_error`, `internal_error`. Each response also carries an `X-Request-ID`
header, and every log line for that request is tagged with it.

## Environment

| Var | Default | Notes |
|---|---|---|
| `AZURE_STORAGE_CONNECTION_STRING` | — | required; unset fails at boot |
| `BLOB_CONTAINER_NAME` | `data-archive` | where ingestion_cleaning archives |
| `DATA_BLOB_REFRESH_SECONDS` | `60` | how often the container is re-listed |
| `DATA_WINDOW_HOURS` | `168` | hours of readings kept in memory (7 days, about 25 MB for 24 hosts). The default range of `/hosts/{host}/metrics` stays 24 h |
| `LOG_LEVEL` | `INFO` | root log level |
| `ENV` | `local` | environment name, logged at boot |

## Tests

```bash
pytest services/data/tests   # or plain `pytest` from the repo root
```
