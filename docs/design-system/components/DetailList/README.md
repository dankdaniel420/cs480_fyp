# DetailList

Label–value pairs describing one object, such as the facts of an incident or a host.

## Use
- Two columns: labels in `ink-muted` (160px), values in `ink`. A `rule` under each row, `space-2` vertical padding.
- Values may be text, tabular numbers, `code` IDs, a StatusBadge or an Avatar with a name. An em dash (—) for missing values.
- Use it for six to fifteen facts; for fewer, write a sentence.

## Consumer provides
`items` (`{label, value}`).
