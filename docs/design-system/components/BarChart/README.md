# BarChart

Counts per period (alerts per day, incidents per host) in the UBS bar style: beige bars, one red bar for the period the chart is about.

## Use
- Bars `chart-bar`, the highlighted bar `chart-highlight`. One highlight per chart; usually the latest period or the outlier being discussed.
- Value labels above every bar in `ink` 12px/600 — beige is only 1.7:1 on white, so the label carries the number. No y-axis or gridlines needed when every bar is labelled.
- Square bars (`radius-0`), equal widths, gaps about two-thirds of a bar. `ink` baseline.

## Consumer provides
Categories with values, which one to highlight, the unit.

## Don't
Stacked bars with more than three segments, 3D, gradient fills, or a legend for a single series.
