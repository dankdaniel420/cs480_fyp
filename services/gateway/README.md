# Gateway

FastAPI backend-for-frontend for Sentinel. Owns authentication and serves the
built [frontend](../../apps/README.md) bundle, so the browser talks to a
single origin (`:8000`) — no CORS in dev or in Docker. Also proxies read-only
read-only routes to the backend services — `/api/judge/*` → the
[judge service](../judge/README.md), `/api/data/*` → the
[data service](../data/README.md) — and detection and prediction will land
here the same way. Forecasts come through the judge (`/api/judge/forecasts`):
backend services talk to the judge, and only the judge to the frontend.

## Prerequisites

- Python 3.13+
- Postgres reachable at `POSTGRES_DSN` (the repo's `docker-compose.yml` runs
  the gateway's own on `:5432`, database `anomaly`; the judge has a separate
  one on `:5433`)

## Run locally

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

cp .env.example .env   # then edit if your Postgres/secret differs
set -a && source .env && set +a

.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --reload --port 8000
```

`http://localhost:8000/health` should return `{"status": "ok"}`. On first
boot with an empty `users` table, it seeds one account from
`BOOTSTRAP_ADMIN_USER` / `BOOTSTRAP_ADMIN_PASSWORD` — no forced password
change; "change password" is a voluntary action, not a login gate.

## Environment

See `.env.example`. `POSTGRES_DSN` and the `JWT_*` keys are read via
`os.environ[...]`, not `.get()` — a missing value crashes the process at
boot instead of silently running insecurely.

| Var | Default | Notes |
|---|---|---|
| `POSTGRES_DSN` | — | required, SQLAlchemy URL (`postgresql+psycopg://...`) |
| `JWT_PRIVATE_KEY` | — | required, ES256 (P-256) private key PEM; signs access tokens |
| `JWT_KEY_ID` | — | required, the `kid` stamped on new tokens; must be in `JWT_PUBLIC_KEYS` |
| `JWT_PUBLIC_KEYS` | — | required, JSON `{kid: public PEM}`; every key a token may be verified with. The judge gets the same value |
| `ENV` | `local` | `local` disables the `Secure` flag on the refresh cookie |
| `JUDGE_URL` | `http://judge:8000` | judge service base URL for the `/api/judge/*` proxy |
| `DATA_URL` | `http://data:8000` | data service base URL for the `/api/data/*` proxy |
| `BOOTSTRAP_ADMIN_USER` / `_PASSWORD` | — | optional; seeds one admin iff `users` is empty |
| `ACCESS_TTL_MIN` | `15` | access token lifetime |
| `NOTIFIER_POLL_S` | `30` | notifier worker only: seconds between polls (compose uses `10`) |
| `REFRESH_TTL_DAYS` | `7` | refresh cookie lifetime |

## Structure

```
app/
  main.py        # FastAPI app, lifespan/seed, router mounting, SPA fallback
  config.py      # env settings, fail-fast on missing secrets
  db.py          # SQLAlchemy engine + session dependency
  models.py      # ORM: users, refresh_tokens, login_attempts
  schemas.py     # pydantic request/response models
  permissions.py # role -> permission map (the only copy)
  security.py    # hashing, ES256 JWT, current_user/require_permission dependencies
  audit.py       # append-only audit_events, mirrored to stdout
  preferences.py # theme/timezone/notification preferences, role defaults, event rules
  notifier.py    # the notifier worker: python -m app.notifier
  routers/
    auth.py      # /auth/*, lockout
    me.py        # /me/*: profile, preferences, sessions, inbox (any session)
    admin.py     # /admin/users (users:manage), /admin/audit (audit:read)
    proxy.py     # GET proxies (monitoring:read) and the judge write routes
migrations/      # Alembic
tests/           # pytest, spins up a scratch database per run
```

## Auth model

- **Access token**: JWT (ES256, 15 min), `Authorization: Bearer`, with `iss`
  `sentinel-gateway`, `aud` `sentinel` and a `kid` header. Only the gateway
  holds the private key; the judge verifies with the public one, so it can
  never mint a token. Key rotation: add the new public key to
  `JWT_PUBLIC_KEYS` everywhere, switch `JWT_KEY_ID`, wait 15 minutes, drop
  the old key.
- **Refresh token**: opaque, sha256-hashed at rest, delivered as an httpOnly
  cookie (`Path=/auth`). Rotates on every use; replaying an already-rotated
  token revokes every live session for that user (theft/reuse detection).
- **Passwords**: Argon2, constant-time verification against a dummy hash when
  a username doesn't exist (no enumeration by timing).
- **Lockout**: 5 failed logins for a username in 15 minutes return `423
  {"detail": {"retry_after": seconds}}` until the oldest ages out, right
  password or not. A successful login resets the count.

## Roles and permissions

Routes check permissions, never role names. The map lives in
`app/permissions.py`; the token carries the role's `perms`.

| Permission | Viewer | Operator | Admin |
|---|:-:|:-:|:-:|
| `monitoring:read` (the judge, data and RCA GETs) | ✓ | ✓ | ✓ |
| `alerts:acknowledge` | | ✓ | ✓ |
| `alerts:feedback` (real incident / false alarm) | | ✓ | ✓ |
| `thresholds:write` | | | ✓ |
| `users:manage` | | | ✓ |
| `audit:read` | | | ✓ |
| `models:view` (the model-health page, `/api/monitoring/*` GETs) | ✓ | ✓ | ✓ |
| `models:retrain` (retrain and promote the MoE model) | | | ✓ |

- **Reads trust the token** (stale for at most 15 minutes after a demotion).
  **Writes reload the user** and recompute perms from their current role, so
  a demotion or deactivation bites on the very next write.
- An admin can't change their own role or deactivate themself, and the last
  active admin can't be demoted or deactivated (`409`).
- **Audit**: every write, every `403`, and every user change (before/after)
  goes to `audit_events`, which a trigger keeps append-only, and is mirrored
  as a JSON line on stdout. Passwords and tokens are never recorded.
- **Deny by default**: `tests/test_rbac.py` fails on any route that has
  neither `require_permission` nor a place on its public allowlist.

## API

| Route | Auth | Does |
|---|---|---|
| `POST /auth/login` | — | `{username, password}` → access token + refresh cookie + user |
| `POST /auth/refresh` | refresh cookie | rotates, returns a new access token |
| `POST /auth/logout` | refresh cookie | revokes the current session |
| `POST /auth/logout-all` | bearer | revokes every session for the user |
| `GET /auth/me` | bearer | current user and `permissions` from token claims |
| `POST /auth/password` | bearer | change your own password, revokes other sessions |
| `GET /api/judge/*`, `/api/data/*`, `/api/rca/*` | `monitoring:read` | read-only proxies |
| `POST/DELETE /api/judge/verdicts/{id}/acknowledgement` | `alerts:acknowledge` | `{note?}`, forwarded to the judge as the user |
| `POST /api/judge/incidents/{id}/comments` | `alerts:acknowledge` | `{text}` (1-1000); audited as `incident.comment` with the text |
| `POST /api/judge/incidents/{id}/resolution` | `alerts:acknowledge` | optional `{note}` (up to 500); audited as `incident.resolve`, with the note when given |
| `GET /api/judge/assignees` | `alerts:acknowledge` | active users whose role holds it, by name: `[{id, name, username, role}]` |
| `PUT /api/judge/incidents/{id}/assignment` | `alerts:acknowledge` | `{assignee_id, note?}`; 422 unless the assignee is active and holds `alerts:acknowledge`; forwards the name from the users table; audited as `incident.assign` |
| `PUT/DELETE /api/judge/incidents/{id}/snooze` | `alerts:acknowledge` | `{hours: 1\|4\|24, reason}` / none; audited as `incident.snooze` / `incident.unsnooze`. While a host is snoozed the notifier skips its muted verdicts |
| `POST /api/judge/handovers` | `alerts:acknowledge` | `{note}`; audited as `handover.create` (target `handover` / `shift`, detail `{note}`). Reads (`GET /api/judge/handover/summary`, `/handovers`) need `monitoring:read` |
| `POST /api/judge/incidents/{id}/reopening` | `alerts:acknowledge` | `{reason}`, audited as `incident.reopen` against the incident |
| `POST /api/judge/verdicts/{id}/feedback` | `alerts:feedback` | `{label, note?}` |
| `PUT /api/judge/policy` | `thresholds:write` | `{confirm_threshold, expected_version, reason}` |
| `GET/POST /admin/users` | `users:manage` | list / create users |
| `PATCH /admin/users/{id}` | `users:manage` | change role / active status |
| `GET /admin/audit` | `audit:read` | filters `actor`, `action`, `target_type`, `target_id`, `from`, `to`; `limit`/`offset`; newest first |

Write routes forward the caller's own bearer token and an `X-Request-ID`
(minted if the browser sent none) to the judge, which verifies the user
again. The Users and Audit pages in the app drive the admin routes.

## Profile, settings and notifications

Every signed-in user, whatever their role, manages their own account under
`/me/*`. Those routes need only a session and act on the token's `sub`; none
takes a user id, so nobody can reach someone else's settings.

| Route | Does |
|---|---|
| `GET /me/profile` | name, username, email, role, permissions, previous sign-in |
| `GET /me/preferences` | theme, timezone (null = the browser's), notification settings and the `allowed_events` the role permits. Role defaults until the first save |
| `PATCH /me/preferences` | any of `theme`, `timezone`, `notifications` (merged over what's in force). `422` for an unknown zone, an event the role doesn't allow, or email with no address on file |
| `GET /me/sessions` · `DELETE /me/sessions/{id}` | live sessions (`current` marks this device, from the token's `sid`) and ending one (audited) |
| `GET /me/notifications?unread=&limit=` · `GET /me/notifications/unread-count` | the in-app inbox, newest first |
| `POST /me/notifications/{id}/read` · `POST /me/notifications/read-all` | mark read |

Email is set by an admin (`POST/PATCH /admin/users`, audited), never by the
user. Ending a session from the settings page refuses that device's next
refresh without the theft response that revokes every session.

**The notifier worker** (`python -m app.notifier`, the `notifier` compose
service) runs from this image in its own container. Every poll it reads new
verdicts (`GET /verdicts?after=` on the judge), new policy versions and new
acknowledgements (this database's audit log), and writes an inbox item for
every active user who chose that event and whose current role still allows
it. The inbox rows, the delivery keys (`notification_deliveries`) and the
read cursor (`notifier_cursor`) commit together, so a restart or a second
worker never delivers twice. Items older than 30 days are purged.

| Event | Who can choose it | On by default for |
|---|---|---|
| `alert.confirmed` | every role | every role |
| `alert.inconclusive` | every role | nobody |
| `alert.acknowledged` (someone else's) | every role | nobody |
| `threshold.changed` (someone else's) | `thresholds:write` | admins |

`alert.assigned` is not in the table: it is not a subscription. Being handed an
incident (an `incident.assign` audit row) always puts one item in the assignee's
inbox, unless they are inactive, have in-app off, or assigned it to themselves.

Email delivery is deferred (SCRUM-188): the preference document already has
the email fields, but the worker records no email deliveries yet.

## Tests

```bash
.venv/bin/pytest tests -q
```

Spins up and tears down a real `anomaly_gateway_test` database via Alembic —
point `TEST_POSTGRES_DSN` / `TEST_POSTGRES_ADMIN_DSN` elsewhere if you're not
using the default local Postgres.

## Migrations

```bash
.venv/bin/alembic revision --autogenerate -m "describe the change"
.venv/bin/alembic upgrade head
```

Schema lives in Teck Ren's shared `anomaly` database, not a gateway-owned one.

## Docker

`infra/gateway/Dockerfile` is multi-stage: a `node` stage runs `npm ci && npm
run build` on `apps/`, then a `python` stage installs this service and copies
the built bundle in as `dist/`. `entrypoint.sh` runs `alembic upgrade head`
before starting uvicorn. Build from the **repo root** (the compose file's
build context), not from `services/gateway/` — the Dockerfile needs `apps/`
too:

```bash
docker compose up --build gateway postgres
```
