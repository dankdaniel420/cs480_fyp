# Select

A labelled single-choice dropdown built on Radix Select.

## Use
- Trigger matches TextField: `control-md`, `line` border, `surface`, a 16px chevron in `ink-muted`.
- List: `surface` with a `rule` edge, no shadow, 6px below the trigger. Highlighted option `panel`; the selected option in `red-ink` and 600 with a check.
- More than ~12 options: add search, or use a combobox.

## Consumer provides
`label`, `options` (`{value, label}`), `value`, `onChange`; optional `disabled`.
