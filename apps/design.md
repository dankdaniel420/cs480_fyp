# Frontend Design System

All frontend work in this repository must follow this document. Theme tokens live in `src/app/Index.css`; the full system (brand book, component guidelines and previews, data-visualisation guide) is in [`docs/design-system/`](../docs/design-system/README.md), a snapshot of the Sentinel design system at https://claude.ai/artifact/9Efn8XtJUrg9VSoPNHKfFv.

The product is an infrastructure monitoring and predictive-failure dashboard for a financial organization. It looks like a UBS document — white page, black type, thin grey rules, pebble-grey panels, UBS red in small doses — and is minimalist because operators scan it under pressure. Content is about servers, machines, alerts, reliability and operational risk, never banking, portfolios or wealth.

## Tokens

Use Tailwind theme tokens only (`bg-*`, `text-*`, `border-*`, `fill-*`, `stroke-*`):

| Token | Use |
| --- | --- |
| `canvas` | Page ground (plain white in light). |
| `surface` | Inputs, menus, popovers, sidebar, topbar. |
| `panel` | Pebble grey: hover rows, side panels, selected/pressed fills, skeletons. |
| `rule` | Hairlines: dividers, table rows, popover edges. Default border colour. |
| `line` | Control borders (inputs, selects, secondary buttons, checkboxes). |
| `ink` | Titles, body text, primary button fill, table header rule. |
| `ink-muted` | Labels, captions, table headers, inactive nav, secondary text. |
| `ink-subtle` | Placeholders, separators, empty-state icons. Never essential text. |
| `on-ink`, `ink-hover` | Label on and hover fill of an `ink` button. |
| `red` | UBS red. Accent bars only: active nav item, lockup. |
| `red-strong` | Highlighted chart series. |
| `chart-line` | UBS red (`#e60000`), both themes: every chart's observed series line and its latest-point marker. |
| `red-ink` | Red as text: a selected option in a list. |
| `focus-ring` | Focus outline (`outline-focus-ring`). |
| `critical`, `warning`, `positive`, `info` (+ `-surface`) | Status. Text/markers use the colour; banners use the `-surface` tint. |
| `chart-bar`, `chart-highlight`, `chart-band`, `chart-anomaly-region`, `chart-window` | Chart marks (see Charts). |
| `overlay` | Scrim behind dialogs and the mobile sidebar. |

- No hex values, arbitrary colours or Tailwind palette colours (`red-500`, `gray-200`…) in components. Add a token to `Index.css` first.
- Light, dark and system themes must stay legible; never use `ink` as a fixed background except the primary button and tooltips, which invert by design.

## Shape, type, space

- Radius: `rounded-sm` (2px) on controls only — buttons, inputs, selects, menus, badges, tooltips. Panels, cards, tables, stat blocks and banners are square (no `rounded-*`). `rounded-full` only for avatars, radio buttons and status dots that already are dots.
- No shadows (`shadow-*`), no gradients, no coloured left-border cards. Hierarchy comes from white space, `rule` hairlines and `panel`.
- Font: Source Sans 3 (`font-sans`, loaded in `index.html`). Weights 300 (big numbers), 400, 600 (emphasis, buttons, labels), 700 (page title only). No `font-medium`, no `font-bold` except the page title, no `uppercase`, no `tracking-[…]` letter-spacing.
- Type scale: page title `text-[26px] leading-8 font-bold`; section heading `text-xl font-semibold`; panel heading `text-base font-semibold`; body `text-sm` (14/20, the default); label/caption `text-xs` (12/16); big numbers `text-[40px] leading-[48px] font-light tabular-nums`.
- `.eyebrow` is the label style (12px, 600, `ink-muted`, sentence case).
- Spacing: 8px grid. Panel padding `p-6`, between page sections `space-y-8`, control heights `h-10` (default) / `h-8` (compact, in tables and toolbars).
- Numbers: `tabular-nums` in tables and stats; a space before units in tables ("97.2 %"); em dash for missing values.
- Copy: sentence case everywhere; no exclamation marks, emoji or "successfully"; keep existing wording unless it's wrong.

## Shared components (`src/shared/ui`) — use these first

- `Button` — `variant` primary (ink, one per view) / secondary (outlined) / ghost; `size` md / sm. Buttons are never red.
- `PageHeader` — section label, `title-1`, optional meta and actions; ends with a `rule`.
- `StatBlock` — headline number with a grey accent bar. Pass `tone` critical / warning when the number needs action: tinted ground, coloured bar and value. Never tone a plain count. Replaces bordered metric cards; up to four in a `grid grid-cols-2 lg:grid-cols-4 gap-8` row.
- `Banner` — `tone` critical / warning, `title`, optional detail and `action`: what needs action on the page, at the top. Use it for problems (unowned alerts, a forecast breach, a retrain due), not for form errors.
- `StatusBadge` — `tone` critical / warning / positive / info / neutral: 8px square marker + `ink` word. Replaces tinted status pills in tables and lists.
- Dates: never `<input type="date">`; use `DatePicker`.
- `Select`, `DatePicker` (single date or range in a Radix Popover; values are `YYYY-MM-DD`, pass `max` = today for monitoring data), `Breadcrumb`, `LoadingState`, `EmptyState`, `ErrorState`, `ErrorBoundary`.

## Recipes (Tailwind)

- **Section/panel**: no box. `<section>` with a `text-base font-semibold` heading and content below, separated from siblings by space or a `border-t border-rule pt-6`. Use a `bg-panel p-6` block only for a side panel or key-message banner.
- **Data table**: `className="data-table"` on `<table>` (ink header rule, `rule` row lines, hover `panel`, tabular numbers). First column `font-semibold`, numbers `text-right`. No zebra stripes, outer border or rounded wrapper.
- **Detail list** (label–value): `grid grid-cols-[160px_1fr]`, each `dt`/`dd` `border-b border-rule py-2`, `dt` in `ink-muted`.
- **Banner**: `bg-{tone}-surface p-4`, title `font-semibold text-{tone}`, body `text-ink-muted`. Square.
- **Problems first**: a page that can be in trouble opens with a `Banner` naming what needs action (counts and the hosts, linked) above its stats. All-clear wording only when every signal agrees, never from one signal (CPU) while another (open alerts) disagrees.
- **Input/textarea**: `.input` class (or the same classes with `min-h-24 py-2` for a textarea), label above in `.eyebrow`.
- **Checkbox/radio/switch** (Radix): 16px box `rounded-sm border border-line bg-surface`, checked `border-ink bg-ink text-on-ink`; radio `rounded-full`, checked = `border-ink` + 8px `bg-ink` dot; switch track `h-[18px] w-8 rounded-sm border border-line`, checked `bg-ink border-ink`, thumb 12px square `bg-ink-muted` → `bg-on-ink`.
- **Toggle / segmented**: `h-8 rounded-sm border border-line px-3 font-semibold text-ink-muted`, pressed `border-ink bg-panel text-ink`.
- **Dialog**: overlay `bg-overlay`; content `w-[440px] max-w-[calc(100vw-2rem)] rounded-sm border border-line bg-surface p-6`, title `text-xl font-semibold`, description `text-ink-muted`, footer `mt-6 flex justify-end gap-2` (ghost Cancel, primary verb).
- **Menu/popover**: `.menu-content`, `.menu-label`, `.menu-item`; selected item shows a check in `text-red-ink`.
- **Progress**: track `h-1 bg-panel`, fill `bg-ink` (or `bg-critical` past a limit); label and tabular value above.
- **Avatar**: `size-8` (or `size-6`) `rounded-full bg-panel text-xs font-semibold text-ink`.
- **Unread/count marker**: `bg-ink text-on-ink` square, 11px, never red.
- **Icons**: lucide, `strokeWidth={1.5}`, 16px inline / 20px in icon buttons. No icon tiles or icons in coloured boxes.

## Charts

- Observed series `stroke-chart-line` (UBS red) 1.5px, latest point `fill-chart-line`, legend swatch `bg-chart-line`; never `ink`, which is white in dark mode. Further series on the same chart are `ink-muted`, dashed (`4 3`) then dotted (`1 3`). Forecast `stroke-ink-muted` dashed (`4 3`) from a "Now" `rule` line; prediction interval `fill-chart-band`.
- Warning window: the span after "Now" that breach chances and warnings cover is a `fill-chart-window` band with a 12px `fill-ink-muted` label above the plot, dropped (the legend names it) if it would touch another label.
- Threshold: dotted `stroke-warning` line with a `fill-warning` label stating the limit.
- Anomaly: `fill-chart-anomaly-region` over its time range, a 4px `fill-chart-highlight` point, and a `fill-red-ink` label with the time. On the red series line the region and label carry it, not the marker's colour.
- `chart-highlight` is `#bd0013` in light and `#ff7a70` in dark, so it keeps 3:1 against the canvas in both.
- Bars `fill-chart-bar`, the one highlighted bar `fill-chart-highlight`; label every bar's value in `fill-ink`.
- Grid: `stroke-rule` horizontals only, `stroke-ink` baseline, axis text `fill-ink-muted` 12px. No chart borders or boxes.
- Counts that split a total (outcomes, who judged) are a split bar: one horizontal bar of SVG rects, a text legend with a count on every part. Counts per period are columns with the value above each bar and number rows beneath instead of a y axis. Draw marks as SVG rects, never `div` backgrounds (they do not print by default); keep words in HTML at 12px.
- The highlight is the numerator: the chart's title is a label and "N of M", and the marks that make N are `chart-highlight`. A bar under 10 items is one cell per item; a count not yet known (still open, nobody judged) is an outline (`stroke-line`), not a fill.
- One highlight per chart; colour never carries meaning alone. Source in a `text-[11px] text-ink-muted` footnote.

## Loading

- Never a blank page. Every page renders its `PageHeader` (real section and title) before its data; detail pages use the route's title ("Incident") until the data arrives.
- First load of a page or section: `<LoadingState label="Loading incidents…" skeleton="table" slowHint="The judge service is slow to respond." />`. It shows the status line at once, `Skeleton` placeholders in the page's layout (`lines`, `table` or `stats`) after 300 ms, and names the slow service after 10 s.
- Refreshes and polling never show LoadingState again: keep the data on screen.
- Session restore at start-up shows `AppLoading` (the lockup over "Restoring your session…"); nothing else is full-screen.

## Interaction and motion

- Every clickable control shows `cursor-pointer`; disabled controls `cursor-not-allowed` and `opacity-45`.
- Hover: `bg-panel`, text from `ink-muted` to `ink`. Focus: `focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring` on every interactive element.
- No animation or `transition-*` except the loading spinner (`motion-safe:animate-spin`) and the sidebar width. Never animate theme changes.
- Use Radix UI Primitives for interactive UI; keep keyboard access, labels and ARIA.

## Components and layout

- Build reusable UI in `src/shared/ui`; keep page-specific UI inside its feature folder under `src/features`.
- Register pages in `src/app/AppRoutes.tsx`; sidebar navigation and breadcrumbs derive from it.

## Review checklist

- [ ] Colours and fonts use theme tokens only; red appears only as nav/lockup accent bars, focus, chart series lines, chart highlights and status.
- [ ] A problem on the page is visible without scrolling: banner or toned StatBlock, not a grey line.
- [ ] Controls `rounded-sm`; structural elements square; no shadows, gradients or uppercase.
- [ ] Interactive controls use `cursor-pointer`, focus outlines and work with the keyboard.
- [ ] Status is a word with a marker, never colour alone.
- [ ] Light, dark and system themes remain legible.
