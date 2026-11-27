# SCRUM-192 Alert feedback buttons — implementation notes

Scope delivered on branch `SCRUM-192-alert-feedback-buttons`, branched from
`SCRUM-191-alert-feedback-api` so the frontend has the feedback API it depends on.

## 1. What was built (frontend only)

- **`shared/lib/Api.ts`** — added `apiSend<T>`: an authenticated mutating request
  that reuses the existing 401 silent-refresh (`apiFetch`) and throws with the
  service's own error message, so 403/404/422 surface as-is instead of a generic
  banner.
- **`features/judge/JudgeApi.ts`** — feedback types (`FeedbackLabel`,
  `FeedbackRecord`, `VerdictFeedback`), `fetchFeedback`, `submitFeedback`, and a
  `canWriteFeedback(role)` mapping.
- **`features/judge/components/VerdictFeedback.tsx`** — the controls: Real
  incident / False alarm buttons, an optional note (≤500 chars, with counter),
  a Change action that reopens the form, and the current label + actor + time +
  revision after a successful write. Disables submission while pending, preserves
  the note on failure, prevents double-clicks, and shows readable error messages.
- **`VerdictCard.tsx` / `JudgePage.tsx`** — the card renders feedback beneath the
  verdict; the page derives `canFeedback` from the signed-in user's role and
  passes it down.

## 2. Chosen resolutions (ticket leaves these open)

- **Permission → role.** The gateway knows `admin` / `ops` / `viewer`; it has no
  perms claim yet (SCRUM-172). `canWriteFeedback` maps `admin` and `ops` to
  `alerts:feedback`; viewers read the label without controls. This is a recorded
  deviation to be replaced by the verified `alerts:feedback` claim when 172 lands.
- **Acknowledged-only controls.** Verdicts have no acknowledgement state yet
  (SCRUM-173/176). `VerdictFeedback` accepts an optional `acknowledged` prop that
  defaults to `true`, so controls show for permitted users; when 176 supplies the
  real state, pass it in and the gating already works. Recorded rather than
  invented.
- **Unlabelled + viewer** renders nothing; there is no label to show and no
  controls to offer.

## 3. Blockers (not faked)

- **Write path.** `fetchFeedback` (GET) works today through the gateway's read
  proxy to the judge. `submitFeedback` (POST) targets
  `/api/judge/verdicts/{id}/feedback`, which the gateway does not yet expose (it
  is a GET-only proxy) and which the judge intentionally fails closed (401) until
  SCRUM-172 verifies tokens and adds the explicit gateway write route. The UI is
  complete; an end-to-end submit is blocked on 172.
- **Acknowledgements.** SCRUM-173/176 are absent from every branch, so the
  "acknowledged alert entry" condition cannot be wired yet; see the
  `acknowledged` seam above.

## 4. Verification

```bash
cd apps
npm ci
npm run lint    # oxlint: clean (exit 0)
npm run build   # tsc -b && vite build: success
```

There is no frontend unit-test runner in this repo (only Playwright e2e, which
needs the full stack and a working write path), so the Definition of Done gate —
lint and build — is what was run. Playwright was not exercised because the
feedback write is blocked on SCRUM-172 and the verdicts page needs the whole
compose stack.

## 5. Remaining completion gates

- Merge of this PR (contains the SCRUM-191 commits it branches from; 191 must
  merge first, or this PR squashes both).
- SCRUM-172 for the gateway write route + verified `alerts:feedback`.
- SCRUM-173/176 for the acknowledged-alert condition.

No detection model, breach line, or live policy was changed; nothing is
auto-applied; no Jira status was touched.
