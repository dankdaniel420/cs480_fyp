# Detection service

[TranAD](https://arxiv.org/abs/2201.07284) (Tuli, Casale & Jennings, VLDB 2022)
on every host's newest 15-minute bucket. It runs in parallel with `prediction`
and `forecasting`: all three receive every cleaned batch from the Service Bus
topic `anomaly-events`, each on its own subscription (`detection` here). A
message carries only the batch's blob name; the service downloads the batch
from the `data-archive` container.

```mermaid
flowchart LR
  sb{{"anomaly-events / detection"}} --> det["detection"]
  det -->|"POST /submit: hosts over their line"| judge
  judge -->|"/api/judge/*"| ui["frontend"]
```

TranAD is unsupervised: a small transformer learns to reconstruct each host's
recent metrics, and a bucket it can't reconstruct is an anomaly. The export has
too few real incidents to train a supervised detector on
(`data/processed/outage_conclusion.json`).

## The model

Trained by `ml/tranad/tranad.ipynb` (about a minute on a CPU) and committed as
`models/tranad/tranad.pt` (55 KB), which the image copies in. The bundle holds
plain tensors only and loads with `torch.load(weights_only=True)`, so loading it
runs no pickled code. It carries the weights, the metric order, each host's
scaling and each host's alarm line, all fitted on the export's first 70%.
`tranad.py` runs the notebook's model code unchanged.

To retrain: run the notebook, replace `models/tranad/tranad.pt`, rebuild the image.

## What it does per batch

1. Adds the batch's readings to a rolling per-host history: the last day on the
   15-minute grid. A batch older than the history (a restarted replay) starts it over.
2. Scores the batch's newest bucket on every host that has a reading in it and
   that the model was trained on, from the 10 buckets (2.5 h) up to it. Inputs:
   10 metrics, each scaled to the host's own training range; `pgSwapOutGB`
   is a running total, so the model reads its increase.
3. A bucket is anomalous when its score, averaged over the metrics, is over the
   host's alarm line. The metrics with the highest scores are the ones behind it.
4. Sends an anomalous host to the judge's `POST /submit` (`source_service:
   detection`) once per episode: not again until a bucket is back under the line.
   - `score` is how far over the line: `1 - 1/ratio`, where `ratio` is the score
     over the line. 0 at the line, 0.5 at twice it, 0.8 (the judge's default
     confirm line) at five times.
   - `detail` names the bucket, the ratio and the top three metrics with their
     readings and share of the score.

Hosts the model wasn't trained on have no scaling or line: they are listed in
`/health` (`unknown_hosts`), not scored.

## How well it does

The notebook's held-out evaluation, the export's last 31 days (after the
training cut), streamed through this service's code one bucket per batch as the
feed delivers it. The service reproduces the notebook's scores to float
precision.

- **1.8 alerts a day** across 24 hosts (0.09% of host-buckets over the line).
- **75% of alerts come within an hour of a breach** the pipeline defines (the
  sustained breaches in `services/forecasting/forecast.py`), where 10% of
  host-time is that close to one.
- Breaches caught (flagged from an hour before one starts until it ends):

  | Metric | Breaches | Caught | By chance |
  |---|---|---|---|
  | `Avg Queue` | 26 | 19% | 0.6% |
  | `LoadAvg` | 19 | 11% | 0.4% |
  | `Avg Wait` | 568 | 6.5% | 0.5% |
  | `Avg_CPU` | 164 | 1.8% | 0.3% |
  | `pgSwapOutGB` | 6 | 50% | 57% |

TranAD flags what is unusual for a host, not every breach: a breach a host has
all the time (a nightly job pushing CPU past 80%) is normal to it. The alarm line
trades alerts against catches; the notebook's `RISK` sweep shows the trade-off
(1e-3 here; 1e-2 gives 13.5 alerts a day and catches 19%).

## Endpoints

| Method | Path | Notes |
|---|---|---|
| `GET` | `/health` | `servicebus_connected`, `model_loaded`, `history_buckets`, `last_batch`, `last_bucket`, `scored`, `over`, `flagged`, `unknown_hosts` |

## Environment

| Var | Default | Notes |
|---|---|---|
| `SERVICEBUS_CONN_STR` | — | required; listen rights on the namespace (the emulator's string locally) |
| `SERVICEBUS_TOPIC` | `anomaly-events` | |
| `SERVICEBUS_SUBSCRIPTION` | — | required, `detection` |
| `AZURE_STORAGE_CONNECTION_STRING` | — | required, to download each batch the message points at |
| `JUDGE_URL` | — | required, the judge's `/submit` |
| `MODEL_PATH` | `tranad.pt` | the bundle; the image copies `models/tranad/tranad.pt` there |

## Tests

```bash
pytest services/detection                  # the committed model on synthetic readings
pytest tests/e2e/test_detection_e2e.py     # the real stack, see tests/e2e/conftest.py
```

History and alert state are in memory: a restart rebuilds them from the
batches that follow.
