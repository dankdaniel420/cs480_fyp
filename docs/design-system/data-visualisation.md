# Data visualisation

How Sentinel shows metrics, forecasts and detections. The rule underneath all of it: one chart answers one question, and the answer is the only thing in colour.

## Pick the chart from the question

| Question | Use | Not |
| --- | --- | --- |
| How did one metric move over time? | LineChart, one series | Area chart, bar chart over time |
| Where is it heading? | LineChart with forecast and `chart-band` interval | A separate forecast chart |
| When did something go wrong? | LineChart with anomaly region, marker and label | Colouring the whole line red |
| How many per period? | BarChart, value labels on bars | Line chart for counts |
| Which hosts are worst right now? | Ruled DataTable sorted by the measure, with a Progress bar per row | Horizontal bar chart of 40 hosts |
| What share of a fixed total? | Progress bar, a split bar (one bar cut into labelled parts) or a sentence ("4 of 312 hosts") | Pie or donut charts, never |
| A single headline figure | StatBlock | A gauge |
| Compare two or three hosts on one metric | LineChart, up to three series: `chart-line`, `ink-muted` dashed, `ink-muted` dotted | More than three series; split into small multiples |

## Colour

- Default marks are `chart-line` (observed lines, UBS red in both themes) and `chart-bar` (bars). Context is `ink-muted` (forecast) and `chart-band` (interval).
- Exactly one emphasis per chart, in `chart-highlight`: the anomaly, today's bar, or the host being discussed.
- Thresholds are `warning` dotted lines with a label, and the label says the limit ("Threshold 90 %").
- Status colours (`critical`, `positive`…) appear in charts only as StatusBadges in a legend or tooltip, never as series colours.
- The highlight is the numerator: the title states a finding as a label and "N of M" ("Breaches warned of: 3 of 4"), and the marks that make N are `chart-highlight`.
- Small totals look small: a bar of fewer than 10 items is drawn as one cell per item, so it can be counted, and no percentage is written from a denominator under 10.
- Not yet known is an outline (`line` stroke, no fill), never a third fill: it reads as the absence of an outcome, not a kind of outcome.
- Colour never carries meaning alone: every highlight has a direct label, and beige bars are always value-labelled because `chart-bar` is only 1.7:1 on white.

## Forecasts and detections

- Forecast lines start at a vertical "Now" `rule` and are dashed. The interval is a filled `chart-band`, and the legend states its coverage ("80 % interval").
- The span a breach chance or warning covers (the 4 h warning window after Now) is a `chart-window` band, labelled. Where the median reaches the breach line outside it, or only briefly, a muted line under the chart says why the chance is low.
- An anomaly is three marks together: a `chart-anomaly-region` over its time range, a 4px `chart-highlight` point at the peak, and a `red-ink` label with the time ("Anomaly 12:50").
- Name the model in the footnote ("Forecast: Chronos-2. Detection: TranAD."), so an operator knows which system produced each mark.
- Never draw a forecast without its interval; a single dashed line overstates certainty.

## Axes, grid and labels

- `rule` horizontal gridlines at three to five round values; an `ink` baseline; no vertical gridlines, no frame, no tick marks.
- Axis labels are `ink-muted` 12px. Put the unit in the title or on the top label ("CPU utilisation, %"), not on every tick.
- Percentages start at 0 and end at 100. Other metrics start at 0 unless the range is narrow and the title says so.
- Time axes use 24-hour times and day-first dates ("08:00", "8 Nov"), with the time zone stated once on the page.
- Label lines at their end instead of using a legend when there are one or two series.

## Numbers

- Use tabular figures everywhere. Thousands get a comma ("1,284"), and percentages one decimal place in tables ("97.2 %"), none in large stat values when the decimal adds nothing.
- Round to what an operator can act on: anomaly scores to 2 places, durations to minutes, bytes to the nearest MB/s.
- Counts per period are columns with the value above each bar and the dates beneath; extra measures go in number rows under the columns instead of a y axis or gridlines. A period with no data shows an em dash and no bar; a zero shows "0" and no bar.
- Missing data is a gap in the line plus an em dash (—) in tables, never a zero.

## Interaction

- Tooltips appear on hover and focus along the time axis. They show the time, then each series with its value and unit, with no colour swatches beyond the legend shapes. Tooltip styling follows IconButton's: `ink` background and `canvas` text.
- Clicking an anomaly opens its incident. Brushing to zoom updates the page's DatePicker.
- Charts refresh in place without animation, and the footnote shows the last update time.

## Chart states

- **Loading:** a Skeleton block the chart's height on first load. On refresh, keep the previous chart.
- **No data:** keep the axes and put one `ink-muted` line in the middle ("No samples from srv-ldn-0412 since 12:40.").
- **Error:** an ErrorState above the chart area, naming the service.

## Accessibility

- Draw marks as SVG rects in a data-unit `viewBox`, with text in HTML: SVG fills print with the browser's default settings (`div` backgrounds do not), and HTML text keeps its size at any width.
- Every chart has an `aria-label` sentence stating its main finding, and a "View as table" link to the same numbers.
- Marks that carry meaning reach 3:1 against the ground. `ink`, `ink-muted` and `chart-highlight` do (in the dark theme `chart-highlight` is the lighter `#ff7a70`, 7.3:1 on the canvas; the light value was 2.8:1 there); `chart-band`, `chart-anomaly-region` and `chart-bar` don't, which is why they never carry meaning alone.
