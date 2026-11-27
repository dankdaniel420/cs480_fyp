# StatusBadge

A word of status led by an 8px square marker in the status colour; the text stays `ink`.

## Use
- Tones: `critical` (confirmed incident, down), `warning` (inconclusive, degraded), `positive` (healthy, resolved), `info` (forecast, notice), neutral (`ink-subtle` marker: unassigned, unknown).
- The word carries the meaning; the colour only reinforces it. `positive` and `critical` are close in lightness, so never show a marker without its word.
- Square marker, not a dot or pill: it echoes the UBS accent bars.

## Consumer provides
`tone` and a one- or two-word label in sentence case.

## Don't
Tinted pill backgrounds for every row in a table — that is the old style. Tinted surfaces are for banners only.
