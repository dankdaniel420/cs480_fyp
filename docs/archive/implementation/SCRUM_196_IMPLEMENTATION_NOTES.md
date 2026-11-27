# SCRUM-196 Alert volume and precision chart — implementation notes

Branch `SCRUM-196-alert-volume-precision-chart` (off `SCRUM-191-alert-feedback-api`).

## What was built

Backend (judge):

- `app/domain/metrics.py` — pure `daily_alert_metrics`: confirmed verdicts
  ("alerts") bucketed into UTC half-open `[from, to)` days, with labelled
  real/false counts and a false-alarm rate defined as labelled false ÷
  (labelled real + labelled false). Unlabelled days return a null rate, never
  zero noise; missing days are zero-filled; the range is bounded to 366 days.
- `app/repositories` — `alert_evidence()`: confirmed verdicts joined with their
  current feedback label (inconclusive verdicts are not alerts).
- `GET /metrics/alerts?host=&from=&to=` (`app/api/routes/metrics.py`) with date
  validation and a documented rate denominator.

Frontend (apps):

- `JudgeApi.fetchAlertMetrics` + `AlertMetrics`/`AlertDayMetrics` types.
- `features/dashboard/components/AlertVolumeChart.tsx` — bars for daily alerts
  and the per-day labelled false-alarm rate, with host/date filters, loading,
  error and empty states, wired into the Dashboard page.

## Chosen resolutions

- **Alert** = a confirmed verdict, counted on its decision timestamp.
- **False-alarm rate denominator** = labelled alerts only (labelled false ÷
  labelled real + labelled false). Live labels cannot identify unalerted
  incidents, so this endpoint is precision, not recall (SCRUM-197 measures
  recall against ground truth).
- **Policy-change markers** are omitted until SCRUM-174 provides versioned
  policy history.

## Verification

```
TEST_DATABASE_URL=... pytest tests -q --cov=app   # 65 passed, TOTAL 100%
ruff check .      # clean
ruff format .     # clean
cd apps && npm run lint && npm run build          # clean / success
```

## Blocker

Nothing here depends on the missing auth (172) or acknowledgements (173/176);
the only deferred piece is the policy-version vertical markers (174).
