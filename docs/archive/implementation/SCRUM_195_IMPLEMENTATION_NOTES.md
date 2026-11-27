# SCRUM-195 Review and apply suggestions — implementation notes

Branch `SCRUM-195-review-and-apply-suggestions` (off
`SCRUM-194-threshold-suggestion-engine`).

## What was built

The ticket's independent, pure parts:

- `app/domain/apply.py` — `merge_host_override` (apply one host's suggestion
  while preserving the global threshold and every other override),
  `remove_host_override` (removal restores global fallback), `format_apply_reason`
  (`operator feedback: N labels`, the ticket's exact wording), and
  `evidence_changed` (a feedback relabel invalidates a suggestion without a
  policy version bump).
- `tests/test_apply.py` — 5 cases.

## Verification

```
pytest tests/test_apply.py -q   # 5 passed
ruff check .                    # clean
ruff format --check .           # clean
```

## Blockers (not faked)

SCRUM-195 is an admin review-and-apply UI on the Thresholds page. Two of its
prerequisites do not exist on any branch:

- **SCRUM-174** — the versioned `PUT /policy` endpoint (with `expected_version`
  → 409 and audit) that Apply must call. The handoff says to extend 174 rather
  than create a second policy store.
- **SCRUM-177** — the Thresholds page and policy-history UI the Suggestions
  section extends.

So the apply/dismiss flow cannot be wired end-to-end yet; this branch supplies
the pure merge/reason/staleness logic that the 174 write path and the 195 UI
will reuse. Dismissal stays local (host + policy version + evidence fingerprint)
per the handoff, since durable dismissal storage is out of scope.

No policy is auto-applied; nothing changes the detection model or live
thresholds.
