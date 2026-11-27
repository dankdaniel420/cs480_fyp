# DatePicker

Pick a single date or a date range from quick presets or a calendar, in a Radix Popover. Replaces the browser's own date inputs in filters.

## Use
- Trigger: a Select-style field with a 16px calendar icon and the range as "1 – 8 Nov 2026".
- Popover: presets on the left (Last hour, Last 24 hours, Last 7 days, Last 30 days, Custom range; the active one in `red-ink` 600), a month grid on the right, Cancel and Apply below.
- Grid: weeks start Monday, 36px tabular day cells. Range ends `ink` with `on-ink`; days between `panel`; today outlined in `ink`; days outside the month `ink-subtle`; future days disabled for monitoring data.
- Arrow keys move by day, Page Up and Page Down by month; Enter selects.
- Dates read day-first ("8 Nov 2026"); times are 24-hour with the time zone shown once per page.

## Consumer provides
`mode` (`single` or `range`), `value`, `onChange`, optional `presets`, `min` and `max`.
