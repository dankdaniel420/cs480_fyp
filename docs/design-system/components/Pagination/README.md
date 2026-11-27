# Pagination

Paging under a DataTable: the visible range and previous/next.

## Use
- `caption` text on the left ("1–25 of 312 entries", tabular figures), two `control-sm` IconButtons on the right. The previous button is disabled on the first page.
- 25 rows per page by default; no numbered page buttons.

## Consumer provides
`page`, `pageSize`, `total`, `onPageChange`.
