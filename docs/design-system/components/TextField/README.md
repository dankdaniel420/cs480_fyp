# TextField

A labelled single-line input: label above, field, then one hint or error line.

## Use
- Label in `label` style (`ink-muted`, sentence case) above the field — never placeholder-only.
- Field: `control-md` tall, `line` border on `surface`, `radius-sm`. Focus: border `ink` plus the `focus-ring` outline.
- Error: border `critical` and a `critical` caption under the field saying what to fix. Set `aria-invalid` and link the message with `aria-describedby`.
- Numbers use `sn-num` (tabular figures).

## Consumer provides
`label`, `value`/`onChange`, optional `hint` or `error` text.
