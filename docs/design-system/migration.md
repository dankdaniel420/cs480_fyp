# Migration

How to move `apps/src` (today's `Index.css` theme) onto this system. Change tokens in `src/app/Index.css` first; most components follow without edits.

## Token map

| Today (`--color-*`) | Becomes | Note |
| --- | --- | --- |
| `canvas` `#f7f7f5` | `canvas` `#ffffff` | The page goes plain white. |
| `surface`, `topbar`, `sidebar`, `sidebar-active` | `surface` | One raised surface. |
| `surface-muted`, `surface-subtle`, `sidebar-hover` | `panel` `#e9eae3` | One hover/panel grey. |
| `border` `#deded8` | `rule` `#bfbfbf` (dividers) or `line` `#8c8c8c` (controls) | Control borders now reach 3:1. |
| `ink`, `ink-muted`, `ink-subtle` | `ink`, `ink-muted`, `ink-subtle` | Values shift to the UBS ink and grey. |
| `ubs-red`, `ubs-red-dark`, `ubs-red-soft` | `red`, `red-strong`, — | `ubs-red-soft` fills go away; selected items use `red-ink` text instead. |
| `bg-ubs-red` on buttons | `ink` fill, `on-ink` label, `ink-hover` | Primary buttons turn black (light fill in dark); red leaves buttons entirely. |
| `brand-ink`, `on-brand*`, `brand-overlay` | `ink`, `on-ink`, — | The dark brand panel on sign-in becomes `panel`, or white with the lockup. |
| `error`, `error-surface` | `critical`, `critical-surface` | |
| `warning*`, `positive*`, `info*` | same names | Light values darkened slightly for contrast. |
| `focus-ring` `#f7bbbb` (pale) | `focus-ring` `#e60000` | A solid ring instead of a pale halo. |
| `overlay`, `scrollbar*` | `overlay`; scrollbar uses `ink-subtle` on `canvas` | |
| — | `chart-bar`, `chart-highlight` | New: chart colours. |

## Rule changes

- `rounded-md` (6px) → `rounded-[2px]`, defined as `--radius-sm: 2px` and used as `rounded-sm`, on controls. Remove the radius from panels, tables and stat cards.
- `font-sans: Inter` → Source Sans 3. Add the Google Fonts link to `index.html`.
- `.eyebrow` (11px uppercase, 0.14em tracking) → the `label` style: 12px, 600, sentence case, `ink-muted`.
- `MetricCard` (bordered card, tinted icon tile) → **StatBlock**: a red accent bar, label, 40px light value and detail line, with no card and no icon tile.
- Severity chips (`bg-error-surface text-error` pills) → **StatusBadge**: an 8px square marker and an `ink` word.
- Bordered panels around tables → ruled **DataTable** directly on the page, with an `ink` rule under the header.
- Sidebar: the red square with an S or ServerCog → **Lockup** (a red bar and the name); the active item gets the red bar instead of a white fill.
- Lucide `strokeWidth` 1.75–1.8 → 1.5.
- `design.md` stays the rule book: update its token list and its radius line ("`rounded-sm` (2px) is the standard radius") to match.
