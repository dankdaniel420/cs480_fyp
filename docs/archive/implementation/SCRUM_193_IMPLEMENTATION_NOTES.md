# SCRUM-193 Per-host threshold overrides — implementation notes

Branch `SCRUM-193-host-threshold-overrides` (off `origin/master`).

## What was built

The ticket's independent, pure parts:

- `app/domain/policy.py` — `validate_host_overrides` (rejects NaN/inf/booleans/
  strings/coercion, requires keys to be non-empty host ids and values strictly
  in `(0, 1)`) and `resolve_threshold(global, overrides, host)` (override wins,
  otherwise global).
- `app/schemas/policy.py` — `Policy` (validated `confirm_threshold` +
  `host_overrides`) and `PolicySnapshot` (the immutable-document contract
  SCRUM-174 will persist: `version`, `reason`, trusted actor, `created_at`).
- `tests/test_policy_domain.py` — 17 cases covering valid maps, absent maps, and
  every rejection path, plus the pydantic schema contract.

## Verification

```
python -m pytest tests -q            # 42 passed, 5 skipped (Postgres)
python -m ruff check .               # clean
python -m ruff format --check .      # clean
```

## Blocker (not faked)

The bulk of SCRUM-193 is "extend SCRUM-174": the append-only `judge_policy`
store, `GET`/`PUT /policy` with `expected_version` (409), and wiring `/submit`
to read one snapshot and persist `policy_version` + `threshold_applied` on the
verdict. **SCRUM-174 does not exist on any branch**, and the handoff says to
extend it rather than create a second policy store, so those pieces are blocked
and left out. This branch contributes the validation/resolution contract that
174 and `/submit` will reuse.

No detection model, breach line, or live policy was changed; nothing is
auto-applied.
