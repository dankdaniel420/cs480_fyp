# SCRUM-197 Feedback loop replay evaluation — implementation notes

Branch `SCRUM-197-feedback-loop-replay` (off
`SCRUM-194-threshold-suggestion-engine`).

## What was built

The replay's scoring core, pure and tested:

- `app/domain/replay.py`:
  - `EvaluationUnit` — one decision (predicted alert vs ground-truth incident).
  - `evaluate` — TP/FP/FN/TN plus precision (`TP/(TP+FP)`), recall
    (`TP/(TP+FN)`) and false-alarm rate (`FP/(TP+FP)`), with undefined
    denominators as `None` (never a fabricated 0/1).
  - `aggregate_fleet` — sums counts across hosts, then computes ratios.
  - `predicted_alerts` — reuses the production `confirms` predicate, so replay
    decisions equal production decisions.
  - `alert_change` / `recall_declined` — before/after reporting that never
    suppresses a recall regression.
- `tests/test_replay.py` — six hand-checkable fixtures.

## Verification

```
pytest tests/test_replay.py -q  # 6 passed
ruff check .                    # clean
ruff format --check .           # clean
```

## Why the one-command replay is not runnable here (not faked)

A reproducible replay needs inputs that are not present in this working tree:

1. **Historical telemetry + ground-truth incidents** — `data/raw/telemetry.csv`
   and a timestamped incident/label mapping. Without them there is no tuning
   or scoring period to split.
2. **The unchanged detector/judge pipeline harness** — the replay must run the
   real detector end-to-end over the telemetry, not a substitute.
3. **A way to apply the tuned policy** — the simulated admin approval needs the
   versioned policy store (`SCRUM-174`) to record versions/reasons and switch
   the judge between the global-only and tuned snapshots.

When those exist, this module plugs in unchanged: feed each scored unit through
`evaluate`/`aggregate_fleet`, report recall changes honestly, and mark every
result as "feedback simulated from ground truth".

No results are fabricated; no detection model or live policy was changed.
