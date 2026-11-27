# Tabs

Switch between views of the same object (a host, an incident) without leaving the page, built on Radix Tabs. An addition: the current app has none yet.

## Use
- Text tabs on a `rule` line, `space-6` apart, `control-md` tall. Active: `ink`, 600, with a 2px `ink` underline. Inactive: `ink-muted`.
- Two to six tabs, sentence case, nouns. Content sits directly below with no panel.
- Use Toggle for filtering one view; Tabs swap whole sections.

## Consumer provides
`tabs` (`{value, label}`), `value`, `onValueChange`, the panels.
