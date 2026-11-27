# Architecture

Sentinel replays Splunk telemetry through a cleaning step, fans each batch out to three independent models over a message bus, and lets a judge turn their outputs into incidents that an RCA service explains and a dashboard serves. A monitoring service scores the prediction model against what actually happened and retrains it.

Every service is a container in `services/`; the dashboard is `apps/`. The same set runs locally with Docker Compose and on Azure Container Apps.

## Diagram

![Sentinel architecture: every service, locally and on Azure](../images/local-architecture.svg)

Each service box shows what it does, its local Docker Compose port and its Azure Container App. The bottom row shows what each piece of shared infrastructure is locally and on Azure. Topics carry only a blob name (a claim check): detection, prediction and forecasting each download the batch from `data-archive` themselves. The diagram is drawn by hand as SVG; edit `docs/images/local-architecture.svg` when a service is added or removed.

## Azure deployment

![Sentinel on Azure: what the Terraform deploys, and the target network design](../images/azure-architecture.svg)

Solid outlines are what `infra/azure` creates today; dashed outlines (the VNet, its subnets, private endpoints, Private DNS, API Management, Static Web Apps, Application Insights, Container Registry) are the target network design, not yet in the Terraform. Today every service is reachable only inside the Container Apps environment except the gateway, which is the one public app and serves the frontend.

## One batch, end to end

1. **cron** calls `POST /ingest` on **ingestion_cleaning**.
2. **ingestion_cleaning** pulls the next slice from **incoming**. The first pull is a seed of history (`REPLAY_SEED_ROWS`, 28 days by default); every later pull is one 15-minute row (`REPLAY_ROWS`). Files dropped into incoming's `pending/` go out as one batch instead.
3. It reshapes the slice from Splunk's wide format to one row per time × host × metric, floors timestamps to 15-minute buckets, uploads it to `data-archive`, publishes the blob name to `anomaly-events`, then acks the file so it is not pulled again.
4. **detection**, **prediction** and **forecasting** each read their own subscription, add the batch to an in-memory rolling history and score it:
   - detection scores each host's newest bucket;
   - prediction scores every new bucket and archives all scores for monitoring;
   - forecasting forecasts the next 12 hours of every series and the chance of a sustained breach in 1, 4 and 12 hours.
5. Flagged hosts go to the **judge** (`POST /submit`); every forecast goes to `POST /forecasts`. The judge stores verdicts and incidents in Postgres and holds each host's newest forecast in memory.
6. **rca** polls the judge for confirmed verdicts, pulls the host's metrics from **data**, and stores a root-cause result. **notifier** polls the judge and writes users' in-app inboxes.
7. The **gateway** authenticates users, checks their role, proxies `/api/*` to judge, data, rca and monitoring, and serves the **dashboard**.

## Services

| Service | Folder | What it does | Reads | Writes |
| --- | --- | --- | --- | --- |
| incoming | `services/incoming` | Mock Splunk source: replays `telemetry.csv` slice by slice; demo incident injector when `DEMO_MODE=true` | file share `incoming-data` | slices for ingestion |
| ingestion_cleaning | `services/ingestion_cleaning` | Pulls, cleans and archives each batch, then publishes it | incoming | Blob `data-archive`, topic `anomaly-events` |
| detection | `services/detection` | TranAD anomaly detection on the newest bucket | `anomaly-events`, `data-archive` | judge |
| prediction | `services/prediction` | MoE model: chance a host turns critical soon | `anomaly-events`, `data-archive`, Blob `models` | judge, Blob `predictions`, topic `predictions` |
| forecasting | `services/forecasting` | Chronos-2 12-hour forecasts and breach risk | `anomaly-events`, `data-archive` | judge |
| judge | `services/judge` | Turns model outputs into verdicts and incidents; feedback, policy, handover | model submissions | Postgres `judged_results` |
| rca | `services/rca` | Explains confirmed verdicts (Qwen via an OpenAI-compatible endpoint, template when none) | judge, data | Postgres `rca` |
| monitoring | `services/monitoring` | Stores every prediction, scores it against the archive, retrains and promotes the MoE model | topic `predictions`, `data-archive`, judge labels | Postgres `monitoring`, Blob `models` |
| data | `services/data` | Metrics API over the cleaned archive | `data-archive` | — |
| gateway | `services/gateway` | Login, sessions, RBAC, audit; proxies the API; serves the built dashboard | judge, data, rca, monitoring | Postgres `anomaly` |
| notifier | `services/gateway` (`python -m app.notifier`) | Fans verdicts and policy changes out to in-app inboxes | judge | Postgres `anomaly` |
| cron | `services/cron` | Triggers each ingest (a Container Apps Job on Azure) | — | — |
| dashboard | `apps/` | React + TypeScript + Vite UI | gateway `/api` | — |

## Where it runs

| | Local (`docker-compose.yml`) | Azure (`infra/azure`, Terraform) |
| --- | --- | --- |
| Containers | one Compose service each | one Container App each, in one Container Apps environment |
| Message bus | Azure Service Bus emulator | Azure Service Bus (Standard) |
| Blob storage | Azurite | Storage account (Blob + Files) |
| Databases | one Postgres container per owning service | one PostgreSQL Flexible Server, one database per service |
| Secrets | dev values in Compose | Key Vault, read through a managed identity |
| Public entry | gateway on `localhost:8000` | gateway is the only external app |
| Images | built locally | built by CI (`images.yml`) and pulled from GitHub Container Registry |

More detail: [Azure infrastructure](Azure_Infrastructure.md) · [monitoring](../../services/monitoring/README.md) · [forecasting](../../services/forecasting/README.md).
