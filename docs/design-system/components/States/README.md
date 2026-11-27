# States

The three placeholders a page shows instead of data: loading, empty and error.

## Use
- Loading: one line, a 16px spinner and "Loading <thing>…" in `ink-muted`, inside a `rule` box. The spinner only turns when the viewer hasn't asked for reduced motion.
- Empty: centred, a 20px `ink-subtle` icon, a short title and one sentence on what would make data appear.
- Error: `critical-surface`, title in `critical` with the alert icon, a hint naming the service that is down, and a secondary "Try again". Keep any data already loaded visible below it.

## Consumer provides
Loading: `label`. Empty: `title`, `description`. Error: `message`, optional `hint`, optional `onRetry`.
