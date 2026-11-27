# Breadcrumb

The path from a section to the current detail page, above the page title.

## Use
- Ancestors are `ink-muted` links (underline on hover); the current page is `ink` 600 with `aria-current="page"`.
- Separator: a 14px chevron in `ink-subtle`.
- Derive the trail from the route registry; don't hand-write it.

## Consumer provides
`items` (`{label, href?}`); the last item is the current page.
