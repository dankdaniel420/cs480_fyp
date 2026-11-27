# LineChart

Time series for one metric on one host: observed values, the forecast with its interval, the alert threshold and detected anomalies.

## Use
- Observed series: `ink`, 1.5px. Forecast: `ink-muted`, 1.5px dashed, starting at a "Now" rule. Prediction interval: `chart-band` fill behind the forecast.
- Threshold: a dotted `warning` line labelled at the right end ("Threshold 90 %").
- Anomaly: a `chart-anomaly-region` band over its time range, a 4px `chart-highlight` point, and a `red-ink` label with the time. The label is required, not just the colour.
- Grid: `rule` horizontals at round values, an `ink` baseline, axis labels in `ink-muted` 12px. No vertical gridlines, no chart border.
- Header: `title-3` title naming the metric and host, legend on the right; source in `footnote` below.

## Consumer provides
Series points, forecast points with lower/upper bounds, threshold, anomaly ranges, unit, time zone.

## Don't
More than three series in one chart, area fills under the observed line, smoothing that hides spikes, or a y-axis that doesn't start at zero for percentages.
