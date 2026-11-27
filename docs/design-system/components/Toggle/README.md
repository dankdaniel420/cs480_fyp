# Toggle

A button that stays pressed, alone (show or hide a layer) or joined into a segmented group (pick a window), built on Radix Toggle and ToggleGroup.

## Use
- `control-sm` tall, `line` border, `ink-muted` label. Pressed: `ink` border, `panel` fill, `ink` label. Always set `aria-pressed`.
- A segmented group joins up to five toggles with shared borders and outer `radius-sm` corners, for chart time windows.
- More than five options: use Select.

## Consumer provides
`pressed`, `onPressedChange`, a short label; for a group, `options` and `value`.
