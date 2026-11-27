# DataTable

The default way to show lists of hosts, incidents, users and audit entries, ruled like a UBS data table.

## Use
- Header: `label` style in `ink-muted`, with a 1px `ink` rule beneath it.
- Rows: `space-3` padding, a 1px `rule` between rows, hover `panel`. No zebra stripes, no vertical lines, no outer border.
- First column 600 (the row's name); numbers right-aligned with tabular figures and units.
- Placeholder or stale rows go `ink-muted` (`is-muted`), with an em dash for missing values.

## Consumer provides
Columns (header, alignment) and rows; row click navigates to the detail page.
