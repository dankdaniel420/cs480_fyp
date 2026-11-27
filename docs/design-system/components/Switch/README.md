# Switch

A setting that takes effect immediately, built on Radix Switch.

## Use
- 32×18 track with square corners (`radius-sm`) — not a pill. Off: `line` border, `ink-muted` thumb. On: `ink` track, `on-ink` thumb.
- Lay settings out as rows: label and one-line `caption` on the left, switch on the right, `rule` between rows.
- Save on toggle and confirm with a Toast; if saving fails, flip it back and show the error.

## Consumer provides
`label`, optional `description`, `checked`, `onCheckedChange`.
