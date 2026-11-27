Sentinel is an infrastructure-monitoring and predictive-failure workspace. It looks like a UBS document: a white page, black type, thin grey rules, pebble-grey panels and UBS red used in small, deliberate doses. It is minimalist because operators scan it under pressure. Every element either carries data or gets out of the way.

## Principles

- **White space is the container.** Separate regions with space and hairline `rule`s, not cards, boxes or shadows.
- **Red is a signal, not a colour scheme.** `red` appears in three places only: accent bars (stat blocks, the active nav item, the lockup), the focus ring, and chart series: every observed line is UBS red (`chart-line`). Buttons are ink, never red.
- **Square and flat.** Controls are `radius-sm` (2px); panels, tables and bars are `radius-0`. No shadows or gradients anywhere.
- **Data first.** Numbers use tabular figures and units, tables are ruled rather than boxed, and status is a word with a marker.

## Content fundamentals

- Write about servers, machines, alerts, reliability and operational risk. Never about banking, portfolios or wealth.
- Sentence case everywhere: titles, buttons, labels, nav ("Model health", not "Model Health"). No uppercase eyebrows.
- Factual and short. Say what happened and what to do: "Couldn't load incidents", then "The judge service isn't responding on :8012." No exclamation marks, no emoji, no "Oops".
- Lead with the verb on buttons: "Acknowledge", "Try again", "Save thresholds".
- Loading lines name the thing: "Loading fleet status…". Empty states say what would make data appear: "Nothing matches these filters yet."
- Product voice, from the sign-in page: "See failures before they become outages." Address the operator as *you* only when needed; the product never says *I*.
- Lists use an en dash (–) or plain rows, never decorative bullets. Put key figures in 600 weight inside a sentence: "False positives held at **4.1%**."
- Numbers: a space before units in tables ("97.2 %", "412 MB/s"), percentages with one decimal place, and an em dash (—) for missing values.

## Visual foundations

### Colour
- Ground: `canvas` is plain white in light. Raised controls and menus are `surface`, and hover rows and side panels are `panel` (pebble grey). The dark theme mirrors all of this with near-black greys.
- Text: `ink` for titles and body, `ink-muted` for labels, captions and secondary lines. `ink-subtle` (`#767676`, one shade darker than the UBS grey so it reaches 4.5:1 on white) is for placeholders, separators and disabled hints. On `panel` it drops to 3.75:1, so text there uses `ink-muted`.
- Edges: `rule` for hairlines and dividers; `line` for control borders, which must reach 3:1.
- Brand: `red` for accent bars, `chart-line` for chart series lines, `red-strong` for chart highlights, `red-ink` when red must be text.
- Actions: the primary button is `ink` with an `on-ink` label, hover `ink-hover`; it inverts in dark.
- Status: `critical`, `warning`, `positive`, `info`, each with a `-surface` tint for banners only. Status always carries a word. `positive` and `critical` are close in lightness, so colour alone must never tell them apart.
- Focus: a solid 2px `focus-ring` outline at a 2px offset on every interactive element.

### Type
- One family: **Source Sans 3**, the free stand-in for UBS's Frutiger, loaded from Google Fonts at weights 300, 400, 600 and 700. The fallbacks are Segoe UI, then Arial. Don't use Inter, Aptos or a font specific to one component.
- Scale: `display` 40/48 light for headline numbers, then `title-1` 26/32 bold for the page title, `title-2` 20/28 and `title-3` 16/24. Text is `body` 14/20, with `label` and `caption` at 12/16 and `footnote` at 11/16. Host IDs and metric keys use `code` (mono).
- Page header: a `label` line in `ink-muted` (the section), then the `title-1` page title, with `space-1` between them and `space-8` before the content.

### Spacing and layout
- 8px grid (`space-2`) with a 4px half step (`space-1`). Panels pad `space-6`, sections sit `space-8` apart, and major regions `space-12`.
- Shell: a `sidebar` (240px) on `surface` with a `rule` edge, a 56px Topbar, and content up to `content-max` (1280px) with `space-8` side padding. Every page opens with a PageHeader.
- Overlays (Menu, Select, DatePicker, NotificationPanel, Dialog) are `surface` with a `rule` or `line` edge, never a shadow. Only Dialog gets the `overlay` scrim.
- Dashboards open with a row of up to four StatBlocks, then ruled DataTables and charts.
- Controls are `control-md` (40px), or `control-sm` (32px) inside tables and toolbars.

### Borders, shadows and radii
- Use borders and surfaces for hierarchy, never shadows. Popovers and menus get a `rule` edge on `surface`.
- `radius-sm` (2px) for controls, `radius-0` for everything structural, and `radius-full` for avatars and radio buttons only. Switches are square too.

### States and motion
- Hover: `panel` background, with text stepping up from `ink-muted` to `ink`. Hover or pressed primary: `ink-hover`. Disabled: 45% opacity and `cursor: not-allowed`. Every clickable element gets `cursor: pointer`.
- No animation except the loading spinner, which turns only without `prefers-reduced-motion`. Theme changes never animate.

### Loading
- Never a blank page. On every navigation, the shell and the PageHeader (real section and title from the route registry) render at once, with a `caption` line under the title naming what's loading: "Loading incidents…". See PageLoading.
- After 300 ms without data, the content area shows Skeleton shapes in the page's real layout; before that, nothing, so fast loads don't flash. After 10 s, the line names the slow service.
- Data replaces the skeleton in one step. Refreshes and polling never re-skeleton: the data stays and the meta line reads "Updating… · last updated 15:24".
- The only full-screen loader is AppLoading, while the session is restored at start-up: the Lockup centred over "Restoring your session…".
- Loading regions carry `aria-busy="true"`; the loading line is a `role="status"` live region.

### Charts
- Observed lines in `ink`, forecasts dashed in `ink-muted` over a `chart-band` interval, and bars in `chart-bar` (UBS beige). The one thing a chart is about, such as an anomaly or today's bar, is in `chart-highlight`.
- Label values and anomalies directly; colour never carries meaning alone.
- Few gridlines: `rule` horizontals and an `ink` baseline. The source goes in `footnote` under the chart.
- The Data visualisation section has the full rules: which chart answers which question, forecasts, anomalies, axes, numbers and chart states.

## Iconography

- **Lucide** (`lucide-react`), outline only, stroke **1.5**: 16px inline with text, 20px in IconButtons and empty states. In code, icons inherit `currentColor`.
- An icon always sits beside a label, or carries an `aria-label` and a tooltip. No icons in coloured circles, no emoji.
- The `Icons` asset group holds the set the product uses, drawn single-ink in `ink` (#1a1a1a) for preview only. Use the lucide component in code.

## Brand

- Sentinel has no logo file. Its identity is the **Lockup**: the name in Source Sans 3 600 beside a red `accent-bar`.
- The UBS logo, the UBS name and Frutiger are not part of this system and never appear in the product chrome.

## Building with it

- Components are React + Radix primitives styled with these tokens. The previews here are static renditions of the target design, using the `sn-` classes in `components/bundle.css`.
- In the app, expose each token as a Tailwind v4 `@theme` variable (`--color-<name>`, `--spacing`, `--radius-<name>`) and use only those. No hex values or Tailwind palette colours in components.
- The Migration section maps the current frontend onto this system.
