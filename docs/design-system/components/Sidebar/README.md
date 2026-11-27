# Sidebar

Primary navigation: the lockup, section labels and nav items, generated from the route registry.

## Use
- `sidebar` (240px) wide on `surface`, a `rule` on its right edge.
- Items: `control-md` tall, a 16px icon and the label in `ink-muted`; hover `panel`.
- The current page: `ink`, 600, with a `red` `accent-bar` on the left edge — the only red in the sidebar besides the lockup.
- Section names in `label` style, sentence case.

## Consumer provides
Routes with label, icon and section (from `AppRoutes.tsx`); the current path.
