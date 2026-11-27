## Local Deployment

### Steps to run

1. Copy a real Splunk export to `./data/raw/telemetry.csv` (it's gitignored, so it stays local). The `incoming` service replays it from the first row. The first cron pull delivers 28 days (2688 rows), so the forecasting service starts with the full history it was evaluated on; the dashboard shows the last 24 hours of it. Every pull after that adds the next 15-minute reading, so the charts move forward one point a minute. Nothing else feeds the dashboard: with no export here, it stays empty. To send a one-off file instead, drop a csv into `./services/test_data`.

2. `docker compose up --build`      # build images + start everything, logs in foreground
OR `docker compose up -d --build`   # same, but detached (runs in background)

The cleaning service cleans each batch onto a 15-minute grid and archives it
as `<timestamp>/<file>.csv`. The data service reads those back out and serves
them on `:8003` (and through the gateway at `/api/data`), so a file dropped in
step 1 shows up on the dashboard within a cron tick.

To start the replay over from the first row: `docker compose restart azurite incoming data forecasting`. Azurite is on tmpfs locally, so this also clears what was replayed before.

To see transfer of file into azurite, do `az storage blob list --connection-string "DefaultEndpointsProtocol=http;AccountName=devstoreaccount1;AccountKey=Eby8vdM02xNOcqFlqUwJPLlmEtlCDXJ1OUzFT50uSRZ6IFsuFq2UVErCz4I6tq/K1SZFPTOtr/KBHBeksoGMGw==;BlobEndpoint=http://127.0.0.1:10000/devstoreaccount1;" --container-name data-archive`

### Teardown
1. `docker compose down`

### Tests

Each service ships its own top-level `app` package, so the suites can't share
one pytest process. CI runs them as four steps, and so should you:

```bash
pytest                          # ML pipeline, cleaning service, prediction's forecaster
pytest services/data/tests
pytest services/judge/tests     # set TEST_DATABASE_URL to include the Postgres tests
pytest services/gateway/tests   # needs the compose Postgres on :5432
```

Each service's CI job measures coverage of its own code and fails under 95%
(`[tool.coverage]` in `pyproject.toml`). Add `--cov=<service dir>` to see it
locally, e.g. `pytest --cov=services/data/app services/data/tests`.

The dashboard's Playwright tests in `apps/e2e/` drive the same stack in a
browser: `cd apps && npx playwright install chromium && npm run test:e2e`.

`tests/e2e/` drives the running containers over HTTP - no mocks, no imports
from the services. Bring the stack up without `cron` (the suite triggers
`/ingest` itself) and point pytest at it:

```bash
docker compose up -d --build azurite incoming ingestion_cleaning data \
    redis judge-postgres judge gateway-postgres gateway
pytest tests/e2e
```

### Training from cleaned blob data

The UBS training pipeline can read the cleaned CSVs archived by
`ingestion_cleaning` directly from Azure Blob Storage. Set
`AZURE_STORAGE_CONNECTION_STRING` and optionally `BLOB_CONTAINER_NAME` (which
defaults to `data-archive`), then run:

```bash
pip install -e '.[blob]'
python -m gradient_boosted_risk.pipelines.ubs \
    --source blob \
    --start 2026-04-01 \
    --end 2026-04-30
```

`--end` is inclusive: a date-only value covers the whole UTC day. Cleaned blobs
are already 15-minute buckets, so a blob run trains a 15-minute model: lags,
rolling windows, horizons and `sustain` counts are rescaled to keep the same
wall-clock spans (see `config.set_freq`). Every stage of that run, including a
later `--stage train`, needs `--source blob` too. The panel is written to
`data/processed/panel.parquet` and passed to feature engineering.
Local CSV ingestion remains the default when `--source` is omitted.

## To Contribute

This repository follows **trunk-based development** with an **enforced linear history** on `master`. All commits on `master` form a single straight line — no merge commits, no diverging history.

### Core Principles

- `master` is the trunk. It is always deployable.
- Feature branches are short-lived and branch directly off `master`.
- History on `master` stays linear — every commit has exactly one parent.
- Before merging, your branch must be rebased onto the latest `master`.
- Merges into `master` happen via **squash merge**, not a merge commit.

### Workflow

#### 1. Create your branch from an up-to-date master

```bash
git fetch origin
git checkout master
git rebase origin/master
git checkout -b your-branch-name
```

#### 2. Work and commit normally

Commit as often as you like on your branch — these commits will be squashed later, so history within the branch doesn't need to be pristine.

```bash
git add .
git commit -m "Add login form validation"
```

#### 3. Keep your branch up to date

While your branch is open, `master` may move forward. Regularly sync your branch by rebasing (never merging) so your branch stays linear with the trunk:

```bash
git fetch origin
git merge origin/master
```

Resolve any conflicts during the rebase, then continue:

```bash
git rebase --continue
```

If you've already pushed the branch before rebasing, you'll need a force push (only ever to your own feature branch, never to `master`):

```bash
git push --force-with-lease
```

#### 4. Rebase before merging

Immediately before opening or updating a pull request, sync one more time (merge or rebase, per the guidance above) so you're merging against the latest trunk:

```bash
git fetch origin
git merge origin/master
```

#### 5. Merge into master — squash, don't rebase-merge

When your change is approved:

- Do **not** rebase-merge or fast-forward your full branch history into `master`.
- Use a **squash merge**: all commits on your branch are combined into a single commit on top of `master`.
- Write a clean, descriptive commit message for the squashed commit — this is what the rest of the team will see in `master`'s history.

If merging via CLI instead of your Git host's UI:

```bash
git checkout master
git rebase origin/master
git merge --squash your-branch-name
git commit -m "Add login form validation"
git push origin master
```

#### 6. Clean up

```bash
git branch -d your-branch-name
git push origin --delete your-branch-name
```

## To Test
### Workflow
1. `ruff check` - lint check
2. `ruff format --check` - format check (use `ruff format` to auto-reformat)
3. `pytest` - run tests
