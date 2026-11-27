# RadioGroup

One choice from two to five visible options, built on Radix RadioGroup.

## Use
- 16px circle (`radius-full` — the one exception besides avatars), 1px `line` border; selected: `ink` border and an 8px `ink` dot.
- Always under a `label`-style group label; options stacked `space-3` apart.
- More than five options: use Select. Two options that read as on/off: use Switch.

## Consumer provides
`label`, `options`, `value`, `onValueChange`.
