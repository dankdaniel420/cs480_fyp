# Sentinel dashboard (frontend)

React 19 + Vite + Tailwind + Radix dashboard for the Sentinel reliability
platform: live host/alert metrics behind an authenticated session, backed by
the [gateway](../services/gateway/README.md) service.

## Prerequisites

- Node 22+
- The gateway running on `:8000` (see its README) — the dashboard has no
  working login without it.

## Run locally

```bash
npm ci
npm run dev
```

Open `http://localhost:5173`. Vite's dev server proxies `/auth/*` to
`http://localhost:8000` (see `vite.config.ts`), so the app always calls
relative paths and never needs CORS — in dev or in the container. Override
the proxy target with `VITE_API_URL` if the gateway isn't on the default port.

In the full Docker stack, there is no separate frontend origin: the gateway
builds this app and serves the bundle itself (`app.main`'s SPA fallback), so
`localhost:8000` is the only URL that matters there.

## Scripts

| Command | Does |
|---|---|
| `npm run dev` | Vite dev server with HMR |
| `npm run build` | `tsc -b` typecheck, then production build to `dist/` |
| `npm run lint` | oxlint |
| `npm run preview` | Serve the built `dist/` locally |

## Structure

```
src/
  app/          # router, routes registry, theme controller, global CSS
  features/     # one folder per feature (auth, dashboard, judge, shell, theme, metrics)
  shared/       # ui/ (design-system primitives), lib/ (Api.ts, Utils.ts)
```

Pages register in `src/app/AppRoutes.tsx` — sidebar navigation and breadcrumbs
derive from that registry, not from hard-coded nav items.

## Auth

- `features/auth/AuthStore.ts` — zustand store, persisted to `localStorage`
  under `ubs-inspired-session`. Holds the short-lived access token + user; the
  refresh token lives only in an httpOnly cookie the store never touches.
- `features/auth/ProtectedRoute.tsx` — gates routes on `isSessionValid`,
  signs out an expired session.
- `shared/lib/Api.ts` — `apiFetch` wrapper: attaches the bearer token, and on
  a 401 does one single-flight silent refresh (`/auth/refresh`) before
  retrying, so concurrent requests don't each trigger their own rotation.
- Changing your password is a voluntary action from the account menu, not a
  forced first-login gate.

## Design system

All visual/component/route work must follow [`design.md`](design.md) —
theme tokens, Radix-first components, layout rules. Read it before touching
UI.
