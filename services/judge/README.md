# Judge

FastAPI service between the model services and the frontend. Detection,
prediction and forecasting POST each flagged host to `/submit`, which turns it
into a verdict an ops engineer can act on; the dashboard reads `/verdicts`.
Forecasting also POSTs every batch's forecasts to `/forecasts`; the judge holds
each host's newest and the Metrics page reads it back. The frontend reaches all of it through
the gateway's `/api/judge/*`, never a model service directly.

## Run locally

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --reload --port 8002
```

In Docker it is `judge` on the compose network, published on `:8002`.

## Endpoints

| Method | Path | Notes |
|---|---|---|
| `GET` | `/health` | liveness: the process is up |
| `GET` | `/health/ready` | readiness: verdict storage answers; reports the active `policy_version` |
| `POST` | `/submit` | takes a signal, judges it under the current policy, returns the `JudgeResult` (201) |
| `GET` | `/verdicts?limit=50&state=open\|acknowledged` | newest first, `limit` 1–500, optionally by state |
| `GET` | `/verdicts?after=<created_at>,<id>&limit=500` | the verdicts after a keyset cursor, **oldest first**: how the gateway's notifier reads only what's new |
| `GET` | `/verdicts/{id}` | one verdict, 404 if unknown |
| `POST` | `/verdicts/{id}/acknowledgement` | `{note?}`; take ownership; requires `alerts:acknowledge`. 200 / 404 / 409 |
| `DELETE` | `/verdicts/{id}/acknowledgement` | reopen it; requires `alerts:acknowledge`. 200 / 404 |
| `POST` | `/incidents/{id}/comments` | `{text}` (1-1000 characters after trimming); append a `commented` event, on an open or a resolved incident; requires `alerts:acknowledge`. It cannot be edited or deleted. 201 `ActivityEntry` / 404 / 422 |
| `POST` | `/incidents/{id}/resolution` | optional `{note}` (up to 500): the note goes on the `resolved` event, not on the incident; requires `alerts:acknowledge`. 200 / 404 / 422 |
| `POST` | `/incidents/{id}/reopening` | `alerts:acknowledge`. Body `{"reason"}` (1 to 500 after trimming; the actor is the token's). Takes a resolved incident (by hand or gone quiet) back to `open` with its owner, label and history, sets `reopened_at` and adds a `reopened` event; the quiet period then counts from the later of the last flag and the reopen. An already open incident comes back unchanged and writes nothing. 409 with `error.current` = the host's open incident when it already has one of the same kind (real or simulated); 404 for an unknown or demo-reset incident; 422 for a blank reason |
| `PUT` | `/incidents/{id}/snooze` | `alerts:acknowledge`. Body `{"hours": 1 \| 4 \| 24, "reason"}` (reason 1 to 500 after trimming). Snoozes the incident's **host** (one row per host in `host_snoozes`; a new snooze replaces the old, one past its `until` is simply not active) and adds a `snoozed` event. While snoozed, every incident of the host carries `snooze: {until, reason, by_name, created_at}`, and a verdict stored for it has `muted: true` (its `incident_event` stays what it really did) so the gateway's notifier skips it. **A confirmed alert is never silenced:** a confirmed verdict that opens an incident, or turns an inconclusive one confirmed, deletes the snooze, is stored unmuted and adds an `unsnoozed` event (no actor, `cause: confirmed_alert`). 409 (`error.current` = the incident) on a resolved incident, 404 unknown or demo-reset, 422 for other hours or a blank reason |
| `DELETE` | `/incidents/{id}/snooze` | `alerts:acknowledge`. Ends the host's snooze at once and adds an `unsnoozed` event (`cause: manual`) when one was active; returns the incident also when nothing was snoozed |
| `GET` | `/handover/summary?since=` | none. What happened since the last handover (default: its time, or 12 hours ago; 422 when `since` is in the future or over 7 days back): `totals` (the Report's `ResponseTotals`, same rules), `open` (every open real incident: confirmed first, then unowned, then oldest, each with owner, snooze and newest comment), `resolved` (real incidents resolved in the window, with their current `label`, null when never labelled: nothing is inferred), `snoozed` (active snoozes). Alert time |
| `GET` | `/handovers?limit=` | none. Past handovers, newest first (default 6, max 50) |
| `POST` | `/handovers` | `alerts:acknowledge`. Body `{"note"}` (1 to 2000 after trimming). Stores the note with the summary as it is now (a later label does not rewrite it); the author is the token's. 201. A handover changes no incident |
| `GET` | `/incidents/{id}/activity` | everything that happened to the incident, **oldest first**, as `{id, kind, at, actor_name, note, meta}`: people's actions stored in `incident_events` (`acknowledged`, `unacknowledged`, and `resolved` by hand; the actor is the verified token's) plus entries derived from facts the judge already holds (`opened`, `confirmed`, `escalated`, each `labelled` revision, `went_quiet`), so old incidents have their system history. `actor_name` null means the judge itself. Names, notes and times only: no IP or user agent. Open at the judge like every read; through the gateway it is `monitoring:read`, so every role. 404 for an unknown or demo-reset incident |
| `PUT` | `/incidents/{id}/assignment` | `{assignee_id, assignee_name, note?}`; hand an open incident to a colleague (or take it over): replaces the acknowledgement of the incident and all its verdicts and adds an `assigned` event (`meta`: `assignee_id`, `assignee_name`, `from_name`). The gateway has already validated the assignee and filled in the name; the actor is the token's. `note` is required unless the assignee is the actor; requires `alerts:acknowledge`. 200 / 404 / 409 (resolved, `current` is the incident) / 422 |
| `GET` | `/policy` | the policy verdicts are judged by now |
| `GET` | `/policy/history?limit=50&offset=0` | every version, newest first |
| `PUT` | `/policy` | `{confirm_threshold, expected_version, reason}`; requires `thresholds:write`. 200 / 409 / 422 |
| `POST` | `/verdicts/{id}/feedback` | write or replace an operator's label; requires `alerts:feedback`. `{label, note?, basis?}`: `basis` is `operator` (default) or `suggested`, the click on a pre-filled "Confirm real incident"; `suggested` is 422 unless the label is `real_incident` and the judge itself finds a breach that followed the incident |
| `GET` | `/verdicts/{id}/feedback` | current label, or `feedback: null` when unlabelled |
| `GET` | `/verdicts/{id}/feedback/history` | every revision, oldest first |
| `GET` | `/labels/queue?limit=50` | `{waiting, rows[]}`: confirmed, resolved, unlabelled real incidents of the last 28 days (alert time), newest first, test sites left out. Each row has `lead_verdict_id` (label through it) and `evidence`: `{kind: "breach_followed", episode_id, metric, breach_at}` or null. Evidence is a fact the readings show, never a label and never counted as one |
| `GET` | `/labels/summary?since=&host=` | `{since, labelled, real, false_alarm, suggested, waiting, host: {host, labels, needed} \| null}`: labelled incidents whose current label was set after `since`; `host.labels` is all of that host's labels against the 10 the suggestion engine needs |
| `GET` | `/labels?from=&to=` | the labelled incidents placed in the range (UTC days, `to` exclusive, up to 366), oldest first: `incident_id`, `host`, `sources`, `label`, `basis`, `labelled_at`, `first_observed_at`, `last_observed_at`, `peak_score`. No actor and no note. What monitoring will check a model against |
| `GET` | `/policy/{version}/impact` | what a version did, 404 for an unknown one. `same_alerts`: the incidents of the window before the change, judged again from their scores at the earlier and the later version's lines (a host's own line where it has one), as `confirmed / real / false_alarm / breach_followed` counts. `what_followed`: the same counts for the window before and the window after as they were actually judged; `complete` is false, and `followed_hours` says how far it has got, while the window after is still running. Each window is 7 days or as long as the earlier version was in force (`window_hours`). Version 1 has no `from` and no counts. `unscored` counts incidents from before the score column, which cannot be judged again |
| `GET` | `/analytics/scores?from=&to=&source=&host=` | the period's real incidents (alert time, UTC days, `to` exclusive) as a histogram of peak score: 100 bins of 0.01 (`min(99, floor(score*100))`), each with counts by truth class `real`, `false_alarm`, `breach_followed` (unlabelled, a breach followed: evidence, never a label) and `unknown`; empty bins left out. An incident's score is its highest verdict score, among `source`'s when given. Without `host`, hosts that have their own line are left out and counted in `excluded_hosts`; with it, `current` is that host's line. `unscored` counts incidents with no stored score. Nothing unlabelled is ever a false alarm |
| `GET` | `/policy/suggestions` | per-host threshold suggestions from labelled feedback, read-only |
| `POST` | `/forecasts` | one batch's forecasts; each host's replaces its previous one (201, `{"accepted": n}`) |
| `GET` | `/forecasts?host=&limit=50` | each host's newest forecast, newest first, optionally one host's |
| `GET` | `/outlook?limit=50` | the risk outlook: every series whose 4 h breach chance is at or above the flag level, those already over their line first, then soonest expected breach, with the host's open incident and the warning behind it (`pgSwapOutGB` left out: a cumulative counter) |
| `GET` | `/episodes?host=&metric=&incident_id=&outcome=&from=&to=&site=&limit=50` | breach episodes, newest first: a forecast warning and the sustained breach the readings later show, in data time, with `lead_minutes`. `incident_id`: those whose span meets the span of that incident's flags (404 unknown, `[]` simulated). `from`/`to` (UTC days, `to` exclusive): those whose breach, or warning when none followed, is in the range; `site`: the host name's second label |
| `GET` | `/episodes/{id}` | one episode, with `warning_forecast`: the forecast (breach line, chances, steps) of the batch that opened its warning, kept once. Null when there was no warning, or the episode predates migration `0012`. 404 unknown id. The list leaves it out |
| `GET` | `/metrics/lead-time` | breaches seen, how many the forecast warned of, median warning, warnings with no breach; the same by metric |
| `GET` | `/analytics/response?from=&to=&weeks=8&site=&host=` | management analytics in alert time: for a period (UTC days, `to` exclusive, up to 366) and the one before it, confirmed alerts, labelled and false-alarm shares, time to acknowledge, alerts nobody owned, resolved by a person or by silence; splits by source (confirmed, labelled real and false, `breach_followed`: unlabelled with a breach after it, inferred and never counted as labelled; `suggested`, also in each week), site and host, and `weeks` 7-day blocks. Simulated incidents are left out; a share or median is null when it has nothing to divide. 422 on a bad range |
| `GET` | `/analytics/incidents?from=&to=&site=&host=&limit=50` | the period's confirmed incidents, newest first, with owner, label and response times: the rows behind the totals |
| `GET` | `/analytics/prediction?from=&to=&weeks=8&site=&host=&metric=` | prediction analytics in data time (the readings' clock, not the wall clock): for a period and the one before it, breaches warned of or missed, median and total warning, warnings with no breach, still open; the lead-time histogram, "when we said" bands by the chance at first warning, splits by metric, site and host, `weeks` 7-day blocks, `flagged_by` (of the window's breaches, how many detection and prediction had a real verdict for within an hour either side, confirmed or not; null until a verdict carries `observed_at`), and a `baseline`: the host-days a fixed-line monitor would have alerted on (breaches) against the host-days Sentinel raised a confirmed alert on (null until a model service sends `observed_at`). An episode is placed by its breach, or by its warning when none followed. Injected batches open no episode. 422 on a bad range |

`JudgeResult`: `id`, `host`, `verdict`, `reason`, `confidence`, `score`,
`source_service`, `source_id`, `created_at`, `policy_version` (null for
verdicts older than policies) and `acknowledgement` (`{by, by_name, at, note}`
or null). `verdict` is `confirmed` or `inconclusive`. The judge never calls a signal a false positive: that is for
the user to decide after looking at it (not built yet). `score` is the
threshold-comparable input the judge used; older verdicts store `null`.

```bash
curl -X POST localhost:8002/submit -H 'content-type: application/json' \
  -d '{"host":"srv-ldn-014","source_service":"detection","source_id":"det-9001","score":0.91}'
```

## Operator feedback (SCRUM-191)

Operators label a verdict as a real incident or a false alarm. The judge keeps
one current label per verdict and an immutable history of every change, so a
relabel is reconstructable and never erases who said what before.

```bash
curl -X POST localhost:8002/verdicts/$ID/feedback -H 'content-type: application/json' \
  -d '{"label":"real_incident","note":"paged out all night"}'
curl localhost:8002/verdicts/$ID/feedback          # current label, or null
curl localhost:8002/verdicts/$ID/feedback/history  # every revision
```

- **Request body** is exactly `label` and `note`. `label` is `real_incident`
or `false_alarm`; anything else is 422. `note` is optional, trimmed, and capped
at 500 characters (server and UI use the same limit); blank becomes `null`.
- **Actor identity is never taken from the body.** `extra="forbid"` means a
client-supplied `actor_id`/`actor_name` is a 422, not a silently ignored field.
- **Unlabelled is not missing.** `GET` on an existing but unlabelled verdict is
`200` with `feedback: null`; `404` is reserved for a verdict that does not
exist. This contract is a SCRUM-191 decision because the ticket left it open.
- **Retries are idempotent.** The same label, note and actor as the current
revision is a `200` that adds no revision, history entry or audit event. A
changed label, note or actor appends exactly one revision and bumps `revision`.
- **`alerts:feedback`.** A verified operator or admin may write; a viewer gets
`403`; no verified identity gets `401`. The permission rule lives in
`core/security.py` and is independent of how the token is verified.
- **Feedback on unacknowledged verdicts** is accepted at the API. SCRUM-192
restricts the *controls* to acknowledged alerts; no documented service rule
forbids the write, so the condition is enforced in the UI and recorded here.
- **The history table is the audit record.** One immutable row per label change,
with the trusted actor and time; there is no separate outbox in this service.

## Who may write

The judge's user-facing writes (feedback, acknowledgement, policy) need the
user's own access token, which the gateway forwards as `Authorization:
Bearer`. The judge verifies it again with the gateway's **public** ES256 key
(`JWT_PUBLIC_KEYS`) — issuer, audience, expiry and key id — and reads the
permission from the token's `perms` claim; the role -> permission map lives
only in the gateway. The actor is always the verified `sub`/`name`, never the
body or a header. No token or a bad one is `401`; a valid token without the
permission is `403`. Reads, `/submit` and `/forecasts` stay open to the
internal network (service-to-service auth is future work).

## Acknowledgement

A person acknowledging a verdict means "I've seen this and own it" — not that
it is resolved, and not a label. The first acknowledgement wins: a conditional
update only sets it when none is set. The same user again is a safe `200`;
anyone else gets `409` with who and when in `error.current`. `DELETE` reopens
it (a mis-click, or handing it back); the gateway's audit log keeps the history.

## Policy (thresholds)

The confirm threshold is a versioned policy in `judge_policy`, not an env var:

- **Append-only.** Every change inserts version + 1; a trigger refuses
  UPDATE and DELETE. A restore is saving an old version's values again, so the
  history shows it.
- **Lost updates are refused.** `PUT /policy` names the `expected_version` it
  edited; if someone saved in between it is a `409` carrying the current policy.
- **Guardrails.** `0 < confirm_threshold < 1`, both ends exclusive; a `reason`
  of 10–500 characters is required; unknown fields are a `422`.
- **When it applies.** The next `/submit` reads the newest version. It is not
  retroactive: each verdict keeps the `policy_version` it was judged under.
- **Seeding.** With no policy yet, version 1 is seeded from
  `JUDGE_CONFIRM_THRESHOLD` as `system`. After that the env var is ignored.

## Threshold suggestions (SCRUM-194)

`GET /policy/suggestions` is read-only. For every host with at least
`N` labelled verdicts (default 10), it proposes the highest confirmation
threshold that suppresses labelled false alarms while keeping every labelled
real incident confirmed, using the production `score >= threshold` predicate.
The proposed threshold stays within the current threshold ± `step` (default
0.1) and the hard bounds `[0.05, 0.95]`; a host with fewer labels, no false
alarms, a missing/non-finite decision input, or no safe beneficial change gets
`"suggested_threshold": null` and a `diagnostic` instead.

Each host reports `current_threshold`, `suggested_threshold`, `labels_used`,
`real_incident_labels`, `false_alarm_labels`, `labelled_alerts_before`,
`labelled_alerts_after` and `expected_alert_count_change` (after minus before,
so negative means fewer alerts). `policy_version` is the policy they were
computed from; a host's current threshold is its override in that policy, else
the global one. Suggestions never change the policy.

## Environment

| Var | Default | Notes |
|---|---|---|
| `JUDGE_CONFIRM_THRESHOLD` | `0.8` | seeds policy version 1 only; strictly between 0 and 1 |
| `JWT_PUBLIC_KEYS` | — | required, JSON `{kid: public PEM}`: the gateway's ES256 public keys, the same value the gateway gets |
| `DATABASE_URL` | unset | the judge's own Postgres (compose: `judge-postgres`, host `:5433`). Unset keeps verdicts in memory. |

## Known limits

- The judging rule is a score threshold, not a model — the detection and
  prediction models do not emit calibrated scores yet. Replace `_judge()` in
  `app/main.py` when they do.
- Without `DATABASE_URL` verdicts are held in memory and lost on restart. In
  compose the judge always has its own Postgres, so this only affects a bare
  `uvicorn` run and the tests.
- The judge owns `judge-postgres` alone; the gateway's database is separate and
  neither service migrates the other's tables.
- Forecasts are held in memory, newest per host only: a restart shows none
  until the next batch. **Storing every forecast** (a history in Postgres) is a
  future feature. The judge does not use forecasts for verdicts yet.

## Structure

```
app/
  main.py            # composition root: settings, logging, middleware, routing
  config.py          # environment settings, validated at import
  api/
    deps.py          # dependency providers (repository, judge, current actor)
    routes/          # health.py, verdicts.py, feedback.py, forecasts.py
  core/              # context.py, logging.py, errors.py, middleware.py, security.py
  domain/
    judging.py       # the judging rule, pure and transport-free
    feedback.py      # note normalisation and idempotency, pure
  repositories/      # base.py (Protocol), memory.py, postgres.py
  models/            # SQLAlchemy ORM (judge_result.py, feedback.py)
  schemas/           # pydantic request/response models (judge.py, feedback.py, forecast.py)
  db/                # engine and session factory
migrations/          # Alembic (0004 adds verdict_feedback and its history; 0013 their `basis`)
```

Storage is chosen by `DATABASE_URL` in `repositories/build_repository()`:
Postgres when set, memory otherwise. `entrypoint.sh` runs
`alembic upgrade head` before uvicorn whenever a database is configured.

## Errors

Every failure returns the same body, so callers never have to guess:

```json
{"error": {"code": "not_found", "message": "...", "request_id": "..."}}
```

`code` is one of `not_found`, `invalid_request`, `dependency_unavailable`,
`unauthenticated` (401), `forbidden` (403), `http_error`, `internal_error`. Each
response also carries an `X-Request-ID` header — the one the caller sent, or a
fresh one — and every log line for that request is tagged with it.

## Tests

```bash
pytest services/judge/tests   # in-memory; the Postgres cases skip

# Same endpoints against a real database. Point this at a THROWAWAY database:
# the fixture truncates verdicts and their feedback around each test.
TEST_DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5433/judge_test \
  pytest services/judge/tests
```
