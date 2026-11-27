# Toast

A short, temporary confirmation or alert in the bottom-right corner, built on Radix Toast. It's an addition: the current app has no toast, and this one reuses the StatusBadge marker and the control edge.

## Use
- `surface` with a 1px `line` edge, `radius-sm`, 360px wide, no shadow. Stack up to three, `space-2` apart, `space-6` from the bottom and right edges, newest at the bottom.
- Title in `body-strong` led by the 8px square status marker (`critical`, `warning`, `positive`, `info`, or neutral). An optional line of `ink-muted` text sits under it.
- At most one action, an underlined `ink` text button ("Undo", "Try now"), plus a dismiss IconButton.
- `positive`, `info` and neutral toasts close after 5 s, pausing while hovered or focused. `critical` and `warning` toasts stay until dismissed.
- Announce with `role="status"`; `critical` uses `role="alert"`.

## Copy
Past tense, short: "Incident acknowledged", "Thresholds saved". Never "successfully" or an exclamation mark. Errors say what failed and what happens next: "Couldn't reach the judge service", then "Retrying in 30 s."

## Consumer provides
`tone`, `title`, optional `description`, optional `action` (`{label, onClick}`).

## Don't
Use a toast for anything the operator must act on to keep working; use an ErrorState or a dialog instead. Don't toast what the page already shows.
