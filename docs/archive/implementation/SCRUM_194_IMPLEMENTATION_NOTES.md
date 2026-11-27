# SCRUM-194 Threshold suggestion engine — implementation notes

Branch `SCRUM-194-threshold-suggestion-engine` (off `SCRUM-191-alert-feedback-api`).

## What was built

- **Decision input persisted** — migration `0005` adds `judge_results.score`; new
  verdicts store the threshold-comparable score, older rows keep `NULL` (unknown).
- **Pure algorithm** — `app/domain/suggestions.py`:
  - `confirms(score, threshold) = score >= threshold` (the production predicate).
  - `compute_suggestion(host, real_scores, false_scores, current, params)` finds
    the highest threshold in `[current-step, current+step] ∩ [0.05, 0.95]` that
    keeps every labelled real incident confirmed (inclusive comparator, so the
    lowest real score is the safety bound) and suppresses ≥1 labelled false
    alarm. Otherwise it returns `suggested_threshold=None` + a `diagnostic`.
  - `suggestions_for_hosts(records, current, params)` groups distinct labelled
    verdicts per host and reports missing/non-finite scores as insufficient
    evidence rather than discarding them.
  - Defaults: `N=10`, `step=0.1`, bounds `[0.05, 0.95]`.
- **Repository** — `feedback_evidence()` returns each labelled verdict's host,
  score, label, revision and labelled-at (a join in Postgres, a dict walk in
  memory).
- **Endpoint** — `GET /policy/suggestions` (read-only) with `policy_version`
  (`null` until 174), `computed_at`, evidence range, a feedback-revision
  fingerprint, and one suggestion per host.
- **Tests** — `test_suggestions.py` (17 cases from the handoff, incl. the three
  illustrative fixtures, exactly-N, equality at the boundary, step cap, bounds,
  missing/non-finite scores, no false alarms, no real incidents, impossible
  safety, out-of-bounds current), `test_suggestions_endpoints.py`, and a Postgres
  join test.

## Verification

```
TEST_DATABASE_URL=... pytest tests -q --cov=app --cov-report=term-missing
# -> 75 passed; TOTAL 99% (floor 95%; suggestions.py 97%)
ruff check .         # clean
ruff format --check .  # clean
```

## Blockers (not faked)

- `policy_version` is `null` and the current threshold is the global
  `JUDGE_CONFIRM_THRESHOLD`, because the versioned `judge_policy` store is
  SCRUM-174 (absent). Per-host overrides (SCRUM-193) will plug into the same
  store; this branch is the "global-only baseline" that SCRUM-197's replay also
  needs.
- Suggestions are never applied automatically; `PUT /policy` and the review UI
  are SCRUM-174/195.

No detection model or breach line was changed; nothing is auto-applied.
