# Textarea

Multi-line free text, such as verdict feedback or an incident note.

## Use
- Same frame as TextField: `line` border, `surface`, `radius-sm`, focus border `ink` plus the `focus-ring`. Minimum 96px tall, resizes vertically only.
- Under it, a `caption` row: a hint on the left, a tabular character count on the right when there's a limit.

## Consumer provides
`label`, `value`, `onChange`, optional `maxLength`, `hint` and `error`.
