# StatBlock

A headline number in the UBS four-column stat style: an accent bar, a label, a light 40px value and one detail line.

## Use
- Up to four per row, `space-8` apart, at the top of a dashboard. Each bar is `line` grey, `accent-bar` wide. A number that needs action takes `tone` critical / warning: `{tone}-surface` ground, `{tone}` bar and value. Red on every bar made a problem look like any other count.
- Label in `ink-muted` body text; value in the `display` style (300 weight, tabular); detail in `caption` or a StatusBadge.
- No card border or background: the bar and white space are the container.

## Consumer provides
`label`, `value` (pre-formatted with its unit), `detail` (text or a StatusBadge), optional `tone`.
