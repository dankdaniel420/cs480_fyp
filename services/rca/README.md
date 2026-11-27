# RCA service

Turns an alert into a root-cause analysis an engineer can act on.

A sibling of the judge. The judge decides whether a flag is real; RCA explains
why. Every minute RCA reads the judge's confirmed verdicts, investigates each new
one, writes a short summary with the evidence behind it, and stores it for the
dashboard. RCA only reads the judge and the data service; only the gateway calls into it
(reads, rating writes and demo reset).

Runs in its own container with its own database. Nothing else in the monorepo
has to change for it to work.

## Run locally

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --reload --port 8004
```

In Docker it is `rca` on the compose network, published on `:8004`.

Without `LLM_BASE_URL` it runs the template path only. That is a working
service, not a degraded one. See "Using a model" below.

## Endpoints

| Method | Path | Notes |
|---|---|---|
| `GET` | `/health` | liveness: the process is up |
| `GET` | `/health/ready` | readiness: storage answers |
| `POST` | `/investigate` | takes an alert, returns the RCA (201) |
| `GET` | `/rca?limit=50` | newest first, `limit` 1–500; `include_reset=true` adds hidden ones |
| `GET` | `/rca/{id}` | one RCA, 404 if unknown or hidden (unless `include_reset=true`) |
| `POST` | `/demo/reset` | body `{"alert_ids": [...]}`: hides those RCAs (sets `reset_at`, never deletes), returns `{"hidden": n}` |
| `PUT` | `/rca/{id}/rating` | user's bearer token with `alerts:feedback`; body `{"rating": "right"\|"wrong", "correct_cause"?, "note"?}`. One rating per RCA; a change bumps `revision`. 401 / 403 / 404 / 422 |
| `GET` | `/rca/{id}/rating` | `{"rca_id", "rating": {...} \| null}`; 404 if unknown or hidden |
| `GET` | `/ratings/summary` | accuracy overall, by cause, by source, and "said X, was Y" corrections; `include_reset=true` counts hidden RCAs |

An alert already investigated returns the stored RCA instead of running again.

```bash
curl -X POST localhost:8004/investigate -H 'content-type: application/json' \
  -d '{"alert_id":"det-9001","host":"3837.ldn.domain.net",
       "detected_at":"2026-08-01T02:00:00Z","source_service":"prediction","score":0.91}'
```

`source_service` is `detection`, `prediction` or `forecasting`. The poller
uses the judge verdict id as `alert_id`, so each verdict is investigated once.

```
```

## How an RCA is built

```
alert
  |
  gather          detector flag + metric trends (data service) + peer rules
  |
  write           one LLM call, must cite evidence
  |
  validate        every sentence points to real evidence, or reject
  |
  finish          LLM summary if valid, template if not
  |
RCA -> Postgres -> dashboard
```

Built with LangGraph. Only the write step calls a model. Everything else is
plain code or HTTP, which is why an RCA costs about one model call.

## Guardrails

**Citations.** Every sentence in the summary must end with the id of the
evidence it used, like `[metric-1]`. A sentence citing nothing, or citing
evidence that does not exist, fails and the RCA falls back to the template.
Coverage must be 100%.

**Always answers.** If the LLM is off, times out, errors, or writes something
uncited, the template builds the RCA from evidence instead. The template
summary is assembled from evidence, so it passes the same check.

**No invented causes.** `likely_cause` comes from a fixed list. Anything else
becomes `unknown`.

**Only real inputs.** An RCA rests on the host's metrics and the models'
results. There are no logs: UBS logs aren't reachable, and the generated ones
used before read as real.

## What an RCA says

The summary is a headline, then one `- ` line per finding, so it reads in
seconds:

```
Memory pressure on 3837: memory use rose from 55% to 93% over the last 60 min, above its 90% alarm line.
- CPU rose from 57% to 97% over the last 60 min, above its 80% alarm line.
- Prediction scored 0.97, at or above the 0.80 confirm threshold.
- Watch 1605, 4232 and 4595 for the next 15 minutes: they followed in 53% of past cases.
```

Each metric is described by its trend over the feed's last hour: where it
started, where it is, a mid-window peak if there was one, and which side of its
alarm line it ends on. The LLM is asked for the same shape (a headline and 2 to
4 findings, plain words, real numbers with units); the template builds it from
the evidence when there is no usable draft.

## Peer warnings

When a host breaches on its own, some hosts at the same site tend to breach
soon after. Those rules are found from history, not assumed.

On the current 3 months of data, 3 of 12 hosts have a rule that holds up:

| Trigger | Warn about | Within | Hit rate | Lift |
|---|---|---|---|---|
| 3837.ldn | 1605, 4232, 4595 | 15 min | 53% | 8.1x |
| 7615.stm | 2138, 3937 | 60 min | 59% | 7.3x |
| 4232.ldn | 1605, 3837, 4595 | 60 min | 29% | 1.9x |

The other 9 hosts get no warning. That is correct, not a gap. `4595.ldn`
actually has a lift of 0.2, meaning a lone breach there makes peer breaches
*less* likely than usual.

### Building the rules

```bash
python -m app.peer_rules data/3months.csv --out data/peer_rules.json
```

Flags let you change the threshold, the horizons, the minimum lift and the
train/test split without editing code:

```bash
python -m app.peer_rules data/3months.csv --threshold 90 --min-lift 2.0 --dry-run
```

It prints what it kept, what it rejected, and why. Run it again when new data
arrives. If the file is missing the service starts with peer warnings off.

### What this is not

There is no dependency graph and no cascade prediction. Correlation between
hosts was tested and the answer was no: the strongest pair correlates at 0.44,
every strong pair is same-site, and every one peaks at lag 0 — they move
together, they do not follow each other. Breaches cluster at fixed hours
(02:00, 07:00, 16:00, 22:00 UTC), which is batch jobs on a shared schedule,
not one host taking another down.

Peer warnings are what that data does support.

## Environment

| Var | Default | Notes |
|---|---|---|
| `DATABASE_URL` | unset | Postgres. Unset keeps RCAs in memory. |
| `JWT_PUBLIC_KEYS` | `{}` | The gateway's public keys by kid, to verify the user on rating writes. Required outside `ENV=local`; empty in local refuses every rating. |
| `JUDGE_URL` | `http://judge:8000` | read-only: `GET /verdicts` |
| `RCA_POLL_SECONDS` | `60` | how often to check the judge. `0` turns polling off |
| `DATA_URL` | `http://data:8000` | host metrics: `GET /hosts/{host}/metrics` |
| `LLM_BASE_URL` | unset | OpenAI-compatible endpoint. Unset = template path only |
| `LLM_MODEL` | `qwen2.5:3b-instruct` | model name |
| `LLM_API_KEY` | `not-needed` | local servers ignore it |
| `RCA_LLM_TIMEOUT` | `120` | seconds before falling back. A small model on CPU is slow |
| `RCA_RULES_PATH` | `data/peer_rules.json` | peer rules file |
| `LOG_LEVEL` | `INFO` | |
| `ENV` | `local` | |

## Errors

Same shape as the judge and data services:

```json
{"error": {"code": "not_found", "message": "...", "request_id": "..."}}
```

`code` is one of `not_found`, `invalid_request`, `dependency_unavailable`,
`http_error`, `internal_error`. Every response carries `X-Request-ID`, and
every log line for that request is tagged with it.

## Structure

```
app/                 read in this order
  main.py            starts the service
  config.py          settings from env vars, checked at startup
  schemas.py         the contract: Alert in, RCA out
  api.py             routes and wiring
  pipeline.py        the LangGraph workflow: gather, write, validate, finish
  evidence.py        gather: detector flag, data-service metric trends, peer warning
  summary.py         write + validate + template fallback
  sources.py         peer rules loader, judge verdicts
  storage.py         where RCAs are kept: memory or Postgres
  db.py              the Postgres table and connection
  core.py            request id, logging, error shape
  peer_rules.py      offline tool that builds data/peer_rules.json
migrations/          Alembic, creates the table
tests/
```

## Tests

```bash
cd services/rca
pytest
```

Runs in memory, no database or Azure needed. Run it from this folder, not
from the repo root — see below.

## Using a model

The summary writer talks to any OpenAI-compatible endpoint. Pick one.

### Ollama, free, runs on your machine

```bash
# install from ollama.com, then:
ollama pull qwen2.5:3b-instruct
ollama serve
```

```bash
LLM_BASE_URL=http://localhost:11434/v1
LLM_MODEL=qwen2.5:3b-instruct
```

In compose, Ollama is behind a profile so it does not start by default:

```bash
docker compose --profile llm up -d ollama
docker compose exec ollama ollama pull qwen2.5:3b-instruct
```

Then uncomment `LLM_BASE_URL` and `LLM_MODEL` in the `rca` service. Inside
compose the host is `http://ollama:11434/v1`, not `localhost`.

Model sizes, roughly: a 3B model needs about 4GB of RAM and answers in a few
seconds on CPU. A 7B needs about 8GB and is noticeably slower. Start at 3B.

### A hosted provider

Same two variables, plus a key.

| Provider | `LLM_BASE_URL` | Example `LLM_MODEL` |
|---|---|---|
| Groq | `https://api.groq.com/openai/v1` | `llama-3.1-8b-instant` |
| OpenAI | `https://api.openai.com/v1` | `gpt-4o-mini` |
| OpenRouter | `https://openrouter.ai/api/v1` | varies |

Groq has a free tier and is fast. OpenAI's `gpt-4o-mini` is cheap — at about
13 RCAs a day this is cents per month.

### What changes with a small model

Small models drop citations more often. The validator rejects those and the
template builds the RCA instead, so nothing wrong reaches an engineer — you
just get more template RCAs and fewer written ones.

Watch that rate. If most RCAs come back with `source: template`, try a larger
model before changing the prompt.

Small models also wrap JSON in markdown fences even when told not to. The
writer strips those, and falls back if the reply still is not JSON.

## Imports not found

Two separate causes. Check which one you have.

### 1. Third-party packages are not installed

`No module named 'fastapi'`, `'langgraph'`, `'sqlalchemy'`.

Nothing is installed yet. Make a virtual environment for this folder:

```bash
cd services/rca
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Windows: `.venv\Scripts\pip install -r requirements.txt`

Then point your editor at `services/rca/.venv` as its interpreter. In VS Code:
Ctrl+Shift+P, "Python: Select Interpreter", pick the one inside `rca`.

### 2. `No module named 'app'`

This one is specific to this repo. There are four top-level `app` packages:

```
rca/app
services/judge/app
services/data/app
services/gateway/app
```

Python has no idea which one you mean. It picks based on what is on the path,
which depends on where you ran the command from.

```bash
cd ML          && python3 -c "from app.config import settings"   # fails
cd ML/services/rca && python3 -c "from app.config import settings"   # works
```

So: **run everything from `services/rca/`, never from the repo root.**

`pytest.ini` in this folder sets `pythonpath = .`, which makes a bare `pytest`
work. Without it you would need `python -m pytest`, because `python -m` adds
the current folder to the path and bare `pytest` does not.

`pyrightconfig.json` does the same job for the editor, so VS Code stops
underlining every `from app...` import.

If the editor still complains, you have the monorepo root open as your
workspace. Open the `rca` folder directly instead, or add it as a second
workspace folder.

### PyCharm / IntelliJ

"Unresolved reference" is PyCharm's wording. `pyrightconfig.json` is for VS
Code and does nothing here. Two settings fix it:

1. **Interpreter.** Settings, Project, Python Interpreter. Add the one at
   `services/rca/.venv`. This clears `alembic`, `fastapi`, `sqlalchemy` and the rest.
2. **Sources root.** Right-click the `rca` folder in the project tree, Mark
   Directory as, Sources Root. This clears `app` and anything imported from
   it, such as `Base`.

### Unresolved `op` and `context` — ignore these

In `migrations/env.py` and the migration files:

```python
from alembic import context, op
```

PyCharm flags both even when alembic is installed correctly. They are built by
alembic at runtime, so there is nothing on disk for the editor to point at.
Both work. Verify it yourself:

```bash
python -c "from alembic import context, op; print('fine')"
```

Leave them. Do not restructure the migrations to silence the warning.

### Other warnings that are not errors

**"Method 'healthy' may be 'static'"** — on `healthy()` in the sources and
repositories. It does not use `self` because it implements a Protocol, and
every implementation must have the same shape. Making it static would break
the contract. Ignore it.

**"British roots ending with '-our'..."** — that is the spellchecker reading
"behaviour" in a comment, not a code problem. Settings, Editor, Proofreading
if it bothers you.

### Quick check: is it real?

Run the import. If it works, the editor is wrong.

```bash
cd services/rca
.venv/bin/python -c "import app.main; print('fine')"
.venv/bin/python -m pytest
```

23 tests passing means the code is fine and the red underlines are editor
setup, not broken imports.

## Still to do

- Real logs, if UBS logs become reachable: a gather step beside `ModelTools`.
- Breach lines for `Avg Wait`, `Avg Queue` and `LoadAvg` (`BREACH_AT` in
  `evidence.py`), so disk I/O can be named as a cause.
- A CI workflow for `services/rca`, like `judge.yml`.

## Wiring into the monorepo

Already done:

- `docker-compose.yml` — `rca` on `:8004`, `rca-postgres` on `:5434`, own volume
- `infra/local/rca/Dockerfile` — build context `services/rca`, like the judge
- `services/gateway/app/config.py` — `RCA_URL`
- `services/gateway/app/routers/proxy.py` — `rca_router` at `/api/rca`
- `services/gateway/app/main.py` — router included

Still to do: add `services/rca/tests` to `testpaths` in `pyproject.toml`, or run it
directly from `services/rca`. It cannot share a pytest process with the
judge and data suites, because all three ship a top-level `app` package.

The gateway proxy forwards GET only, by design. The dashboard reads
`/api/rca/rca` and `/api/rca/rca/{id}` through it. `POST /investigate` is
called service to service, not from the browser, so it does not go through
the gateway.
