# SCRUM-191 Alert feedback API — implementation notes

Scope delivered on branch `SCRUM-191-alert-feedback-api` (based on `origin/master`,
not the stale local `master`, which predates `services/judge` and `services/gateway`).

## 1. Prerequisites checked against code, not Jira status

| Prereq | Expected | Found in repo (all branches) |
|---|---|---|
| SCRUM-172 | ES256 tokens verified in the judge + judge permission dependency | **Absent.** The gateway signs HS256 tokens (`services/gateway/app/security.py`) and does not forward identity; the judge has no auth at all. No `perms` claim, no permission registry. |
| SCRUM-173 | Acknowledgement API and verdict acknowledgement fields | **Absent.** `judge_results` has no acknowledgement fields and there is no ack route. |
| SCRUM-174 | Append-only `judge_policy` + versioned policy API | **Absent.** No policy table, route or module. (Not needed by 191 directly.) |

Search performed: `git ls-tree -r --name-only <every local/remote/tag ref> | grep -iE
"acknowledg|policy|permission|roles|feedback"` returned nothing on any ref. The HLD
cited by the handoff (`planning/hld/roles-and-permissions.md`) does not exist in the
repository.

Because SCRUM-172 and SCRUM-173 are absent, per the handoff I implemented the
**independent persistence, pure logic, schemas, routes and contract tests**, and
reported the exact integration blockers instead of faking token verification or
taking over the roles/permissions epic.

## 2. What was built

- **Persistence** — `verdict_feedback` (one current label per verdict) and
  `verdict_feedback_history` (one immutable row per change; the audit record),
  migration `0004_verdict_feedback.py`, FK `judge_results.id ON DELETE CASCADE`.
- **Repository** — `get_feedback` / `upsert_feedback` / `feedback_history` added to
  the protocol and implemented in memory and Postgres.
- **Concurrency** — Postgres takes a per-verdict `pg_advisory_xact_lock` for the
  whole read-decide-write and the `(verdict_id, revision)` unique constraint is the
  backstop; the in-memory repo uses one lock. Retries are idempotent, concurrent
  relabels serialise.
- **Schemas** — `FeedbackRequest` (`extra="forbid"`), `FeedbackRecord`,
  `FeedbackHistoryEntry`, `VerdictFeedback`.
- **Routes** — `POST`/`GET /verdicts/{id}/feedback`, `GET /verdicts/{id}/feedback/history`.
- **Permission rule** — `core/security.py` (`Actor`, `FEEDBACK_PERMISSION`,
  `Actor.can`) and the `require_permission` dependency in `api/deps.py`.
- **Tests** — pure domain, HTTP contract, and Postgres integration incl. concurrency.
- **Docs** — judge `README.md` gained an "Operator feedback (SCRUM-191)" section.

## 3. Chosen resolutions for the ticket's open questions

- **Unlabelled response:** `GET` on an existing verdict with no feedback is `200`
  `{"verdict_id": ..., "feedback": null}`; `404` is reserved for a missing verdict.
- **Idempotency:** an identical label + note + actor is a `200` with no new revision
  or audit event; any change appends exactly one revision.
- **Feedback on unacknowledged verdicts:** accepted at the API; SCRUM-192 owns the
  acknowledged-only UI condition (no documented service rule forbids the write).
- **Actor fields from the client:** rejected (`422`) via `extra="forbid"`.

## 4. Integration blockers (not faked)

1. **SCRUM-172.** `api/deps.get_current_actor` fails closed with `401` because no
   verifier exists yet. When 172 lands, it replaces that one function to build an
   `Actor` from verified ES256 / issuer / audience / expiry / `perms` claims. Tests
   override it; the permission rule is unchanged. The gateway write route
   (`POST /api/judge/verdicts/{id}/feedback`) is part of that same integration.
2. **SCRUM-173.** Needed before SCRUM-192 can put feedback controls on acknowledged
   alerts. The 191 API does not require acknowledgement.

Result: the feedback subsystem is complete and tested behind a single, documented
auth seam; the end-to-end browser write is blocked on 172.

## 5. Verification commands and results

```bash
# from services/judge, Postgres on localhost:5432
python -m pytest tests -q --cov=app --cov-report=term-missing
# -> 55 passed; TOTAL 99% (floor in pyproject.toml is 95%)

python -m ruff check .          # All checks passed!
python -m ruff format --check . # 48 files already formatted
```

Postgres cases (skipped without `TEST_DATABASE_URL`) cover migration `0004`, relabel
history, idempotent retry, six-thread concurrent relabels, and ON DELETE CASCADE.

End-to-end against the real containers (`docker compose up -d --build redis
judge-postgres judge`, then from the repo root):

```bash
pytest -q tests/e2e/test_judge_e2e.py
# -> 8 passed
```

The suite now covers the feedback contract in the container: an unlabelled
verdict reads back `200 {"feedback": null}` with an empty history, an unknown
verdict is `404`, and a write fails closed with `401` until SCRUM-172. Migration
`0004` was confirmed applied (`alembic_version = 0004`; `verdict_feedback` and
`verdict_feedback_history` present with the label check and
`ON DELETE CASCADE`).

### Findings from the e2e run

- **Python 3.13 annotation shadowing (fixed).** The repository classes define a
  `list` method, so a later `list[FeedbackHistoryEntry]` annotation resolved to
  the method on 3.13 (eager annotation evaluation) and crashed import. Python
  3.14 deferred it, which is why the local suite passed. Fixed by adding
  `from __future__ import annotations` to `repositories/base.py`, `memory.py`
  and `postgres.py`. CI runs 3.13, so its judge test job would have caught it;
  the container caught it here first.
- **No `.gitattributes` (environment, not code).** On Windows, `core.autocrlf`
  checked out `services/judge/entrypoint.sh` with CRLF, so the image failed with
  `exec ./entrypoint.sh: no such file or directory` (the `#!/bin/sh\r` shebang).
  Normalising the working copy to LF let the build run; CI on Ubuntu is
  unaffected. A `*.sh text eol=lf` `.gitattributes` is the durable fix and is
  left out of this branch to keep it scoped to SCRUM-191.

## 6. Remaining completion gates

- Merge of this PR to `master` (Definition of Done for every story).
- SCRUM-172 to turn the fail-closed actor seam into real verification and add the
  explicit gateway write route.
- SCRUM-173 for the acknowledged-alert UI condition (SCRUM-192).

No detection model, forecasting breach line, or live policy was changed; nothing is
auto-applied; no Jira status was touched.
