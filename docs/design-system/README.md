# Sentinel design system

Reference copy of the Sentinel design system: minimalist and UBS-style, with a white page, ink type, pebble panels, square 2px controls, Source Sans 3, and red only for accent bars, focus and chart highlights. The live, editable version is the Claude design-system artifact at https://claude.ai/artifact/9Efn8XtJUrg9VSoPNHKfFv; this folder is a snapshot of it (8 Nov 2026).

The rules the frontend must follow are in [`apps/design.md`](../../apps/design.md); the theme tokens in code are in [`apps/src/app/Index.css`](../../apps/src/app/Index.css). This folder is the reference behind them.

## What's here

| Path | What |
| --- | --- |
| [`brand-book.md`](brand-book.md) | Principles, content and voice, colour, type, spacing, states, loading, charts, iconography, brand. Start here. |
| [`data-visualisation.md`](data-visualisation.md) | Which chart answers which question, forecasts and anomalies, axes, numbers, chart states, accessibility. |
| [`tokens.json`](tokens.json) | Every token with its light and dark value and a usage note. |
| [`tokens.css`](tokens.css) | The same tokens as CSS custom properties, generated from `tokens.json`. |
| [`components/<Name>/README.md`](components) | Guidelines per component: when to use it, what the consumer provides, what not to do. |
| [`components/<Name>/preview.html`](components) | Static rendition of each component, styled by `components/bundle.css`. |
| [`gallery.html`](gallery.html) | Every preview in light and dark on one page. Open it in a browser; it loads `tokens.css`, `components/bundle.css` and the font from Google Fonts. |
| [`assets/Icons/`](assets/Icons) | The lucide icons the product uses, single-ink SVGs for designs and docs. |
| [`migration.md`](migration.md) | How the previous frontend theme mapped onto this system. Done in PR #42; kept for anyone migrating an older branch. |

## Updating

Change the artifact first, then refresh this snapshot and, if tokens changed, `apps/src/app/Index.css` and `apps/design.md` to match. `tokens.css` and `gallery.html` are generated: regenerate them rather than editing by hand.
