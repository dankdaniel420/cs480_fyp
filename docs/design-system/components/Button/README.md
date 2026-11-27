# Button

The one way to trigger an action: a solid ink button for the main action, outlines and plain text for the rest. Buttons are never red.

## Use
- `primary` — the one action a view is for (Acknowledge, Sign in, Save). One per view. Fill `ink`, label `on-ink`, hover `ink-hover`. Inverts in dark (light fill, dark label).
- `secondary` — every other action. `line` border on `surface`, hover `panel`.
- `ghost` — dismissive or low-weight actions (Cancel, Clear filters), in `ink-muted`.
- `sn-btn-sm` (`control-sm`, 32px) only inside tables and toolbars; otherwise `control-md` (40px).

## Consumer provides
A `<button>` (or Radix trigger) with a verb-first, sentence-case label; an optional 16px lucide icon before the label. Disabled buttons keep their label and use `cursor: not-allowed`.

## Don't
- Two primary buttons side by side, or a red button for anything — red is for accent bars. Destructive confirmations use `secondary` with a `critical` label.
- Pill or rounded corners: buttons are `radius-sm` (2px).
