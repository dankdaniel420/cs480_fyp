# Progress

A thin bar for a known fraction: a job's progress or a resource's usage, built on Radix Progress.

## Use
- 4px tall, square ends, `panel` track, `ink` fill. Over a critical limit, the fill turns `critical` and the label says why.
- Label (`label` style) on the left and the tabular value on the right, above the bar.
- Unknown duration: use the loading spinner, not an indeterminate bar.

## Consumer provides
`label`, `value` (0–100), optional `tone`.
