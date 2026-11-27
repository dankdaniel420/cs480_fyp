# FilterBar

The row of filters above a DataTable: search, a few Selects, a DatePicker and Clear.

## Use
- One row, `space-3` gaps, fields bottom-aligned with their labels above. Search first, with a 16px search icon inside the field.
- At most four filters; more go behind a "More filters" secondary button.
- "Clear filters" is a `ghost` button and only appears when a filter is set. Filters apply immediately and are kept in the URL.

## Consumer provides
Filter definitions and values, `onChange`, `onClear`.
