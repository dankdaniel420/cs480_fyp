import { useId, useMemo } from 'react'
import { CHAR_PX, chartHeight, fitTicks, type Tick } from '../../../shared/lib/ChartSize'
import { useMeasuredWidth } from '../../../shared/lib/UseMeasuredWidth'
import { useFormatTime } from '../../../shared/lib/UseFormatTime'
import { StatusBadge } from '../../../shared/ui/StatusBadge'
import type { MetricsDataPoint } from '../DataApi'
import type { MetricForecast } from '../ForecastApi'
import { niceAxis } from '../data/Axis'
import { lineLabelY } from '../data/LineLabels'
import { visibleSteps } from '../data/ForecastSteps'
import { BUCKET_MS, flagLabel, flagRuns } from '../data/FlagRuns'
import { crossingNote, recurrenceNote, WARNING_WINDOW_H, windowLabel } from '../data/ForecastNote'
import { metricAnchor, type MetricDefinition } from '../data/MetricDefinitions'

type MetricsChartProps = {
  data: MetricsDataPoint[]
  metric: MetricDefinition
  // The next 12 hours for this metric, when the forecasting service has one.
  forecast?: MetricForecast
  // At or above this, a breach chance is what the forecasting service flags.
  flagScore?: number
  // Hours after now that the breach chance and warnings cover (the forecast's horizon).
  windowH?: number
  // Data times of flagged buckets to mark, e.g. an incident's.
  marks?: string[]
  // What the window covers, in words.
  period?: string
  // Caption of the corner figure.
  latest?: string
  // Draw the forecast under the readings that followed it, as it stood when it was made (an episode's warning), instead
  // of only what is still ahead of the newest reading.
  showPastForecast?: boolean
}

const chartBounds = { top: 18, right: 20, bottom: 38, left: 54 }

function formatValue(value: number) {
  if (value >= 100) return value.toFixed(0)
  return value.toFixed(2)
}

export function MetricsChart({ data, metric, forecast, flagScore = 0.5, windowH = WARNING_WINDOW_H, marks = [], period = 'the last 24 hours', latest = 'Latest', showPastForecast = false }: MetricsChartProps) {
  const titleId = useId()
  // Drawn in real pixels at the container's width, so the 12 px text is 12 px; the height grows with the width.
  const [box, chartWidth] = useMeasuredWidth()
  const height = chartHeight(chartWidth, 0.3, 240, 340)
  const format = useFormatTime()
  const formatTime = (iso: string) => format(iso, 'time')
  const chartData = useMemo(() => data.flatMap((point) => {
    const value = point[metric.key]
    return value === undefined ? [] : [{ time: point._time, t: Date.parse(point._time), value }]
  }), [data, metric.key])
  // Only what is still ahead of the latest reading: forecasting trails it by a
  // bucket while the next batch is computed, and the forecast runs right of now.
  const steps = useMemo(() => {
    const now = chartData.at(-1)?.t ?? -Infinity
    // A percentage cannot leave 0-100, though the model's range can: clamp it so CPU at "124%" never stretches the axis.
    const clamp = (value: number) => (metric.unit === '%' ? Math.min(100, Math.max(0, value)) : value)
    const steps = (forecast?.forecast ?? []).map((step) => ({ ...step, p10: clamp(step.p10), p50: clamp(step.p50), p90: clamp(step.p90), t: Date.parse(step.time) }))
    return visibleSteps(steps, now, showPastForecast)
  }, [forecast, chartData, showPastForecast, metric.unit])
  const threshold = forecast?.threshold ?? null
  const values = useMemo(() => chartData.map((point) => point.value), [chartData])
  const statistics = useMemo(() => {
    const minimum = Math.min(...values)
    const maximum = Math.max(...values)
    const average = values.reduce((total, value) => total + value, 0) / values.length
    // The axis also has to fit the forecast range and the breach line.
    const shown = [...values, ...steps.flatMap((step) => [step.p10, step.p90]), ...(threshold === null ? [] : [threshold])]
    const low = Math.min(...shown)
    const high = Math.max(...shown)
    return { current: values.at(-1) ?? 0, average, minimum, maximum, axis: niceAxis(low, high, metric.unit === '%' ? 100 : undefined) }
  }, [values, steps, threshold, metric.unit])

  // The host carried no value for this metric in the window: say so rather
  // than plot Infinity / NaN statistics from an empty series.
  if (chartData.length === 0) {
    return (
      <article id={metricAnchor(metric.key)} className="scroll-mt-24">
        <h3 className="text-base font-semibold text-ink">{metric.label}</h3>
        <p className="mt-1 text-sm text-ink-muted">{metric.description}</p>
        <p className="mt-6 text-sm text-ink-muted">No readings for this metric in {period}.</p>
      </article>
    )
  }

  const plotWidth = chartWidth - chartBounds.left - chartBounds.right
  const plotHeight = height - chartBounds.top - chartBounds.bottom
  const chartRange = statistics.axis.max - statistics.axis.min || 1
  // Time on the x axis, not the point index: history can have gaps, and the forecast runs past it.
  const firstTime = Math.min(chartData[0].t, steps[0]?.t ?? Infinity)
  const lastTime = Math.max(steps.at(-1)?.t ?? -Infinity, chartData.at(-1)!.t)
  const xOf = (t: number) => chartBounds.left + ((t - firstTime) / (lastTime - firstTime || 1)) * plotWidth
  const yOf = (value: number) => chartBounds.top + (1 - ((value - statistics.axis.min) / chartRange)) * plotHeight
  const path = (points: { x: number; y: number }[]) => points.map(({ x, y }, index) => `${index === 0 ? 'M' : 'L'} ${x} ${y}`).join(' ')

  const coordinates = chartData.map((point) => ({ x: xOf(point.t), y: yOf(point.value) }))
  const linePath = path(coordinates)
  const currentPoint = coordinates.at(-1)!

  // The forecast starts from the latest reading so it joins the history line.
  const join = showPastForecast ? [] : [currentPoint]
  const upper = [...join, ...steps.map((step) => ({ x: xOf(step.t), y: yOf(step.p90) }))]
  const lower = [...join, ...steps.map((step) => ({ x: xOf(step.t), y: yOf(step.p10) }))]
  const bandPath = steps.length > 0 ? `${path(upper)} ${path([...lower].reverse()).replace('M', 'L')} Z` : ''
  const medianPath = steps.length > 0 ? path([...join, ...steps.map((step) => ({ x: xOf(step.t), y: yOf(step.p50) }))]) : ''

  const yTicks = statistics.axis.ticks
  // Priority order: the ends first, then the middle; a tick that would touch another is dropped.
  const timeTicks = (xs: { x: number; time: string; text?: string }[]): Tick[] => xs.map((t, index) => ({
    x: t.x, text: t.text ?? formatTime(t.time), anchor: index === 0 ? 'start' : index === xs.length - 1 ? 'end' : 'middle',
  }))
  const xTickList = steps.length > 0 && showPastForecast
    ? [{ x: xOf(firstTime), time: new Date(firstTime).toISOString() }, { x: xOf(steps[0].t), time: steps[0].time }, { x: xOf(lastTime), time: new Date(lastTime).toISOString() }]
    : steps.length > 0
    ? [{ x: coordinates[0].x, time: chartData[0].time }, { x: currentPoint.x, time: chartData.at(-1)!.time, text: `now ${formatTime(chartData.at(-1)!.time)}` }, { x: xOf(steps.at(-1)!.t), time: steps.at(-1)!.time }]
    : [0, Math.floor((chartData.length - 1) / 2), chartData.length - 1].map((index) => ({ x: coordinates[index].x, time: chartData[index].time }))
  const all = timeTicks(xTickList)
  const xTicks = fitTicks([all[0], all.at(-1)!, ...all.slice(1, -1)], chartWidth)
  const chance = forecast?.breach?.['4h']
  const flagged = marks.map((time) => Date.parse(time)).filter((t) => t >= firstTime && t <= lastTime).sort((a, b) => a - b)
  // Each flagged bucket is shaded on its own, and only adjacent ones join: the quiet time between flags stays clear.
  const runs = flagRuns(flagged)
  const plotRight = chartBounds.left + plotWidth
  const flagStart = flagged.length > 0 ? xOf(flagged[0]) : 0
  const flagText = flagLabel(runs, (t) => formatTime(new Date(t).toISOString()))
  const flagEndsRight = flagStart > chartBounds.left + plotWidth / 2
  const flagWidth = flagText.length * CHAR_PX
  const flagBox = { left: flagEndsRight ? flagStart - flagWidth : flagStart, right: flagEndsRight ? flagStart : flagStart + flagWidth, y: chartBounds.top - 6 }
  // The warning window: the first windowH hours after now, on the forecast side only.
  const windowEnd = Math.min(xOf(chartData.at(-1)!.t + windowH * 3_600_000), chartBounds.left + plotWidth)
  const showWindow = steps.length > 0 && !showPastForecast
  const windowText = windowLabel(
    currentPoint.x + 4,
    [`Warning window, ${windowH} h`, `${windowH} h window`],
    CHAR_PX,
    chartWidth - 2,
    flagged.length > 0 ? [flagBox] : [],
  )
  const windowBox = showWindow && windowText ? { left: windowText.x, right: windowText.x + windowText.text.length * CHAR_PX, y: chartBounds.top - 6 } : null
  const note = showWindow && threshold !== null && forecast?.sustain
    ? crossingNote({ steps, line: threshold, sustain: forecast.sustain, windowH, now: chartData.at(-1)!.t, current: statistics.current, format: (t) => formatTime(new Date(t).toISOString()) })
    : null
  const recurrence = recurrenceNote(forecast?.basis, forecast?.recent_over)
  const breachText = `breach line ${formatValue(threshold ?? 0)}`
  const breachRight = chartBounds.left + plotWidth
  const breachY = threshold === null ? 0 : lineLabelY(yOf(threshold), breachRight - breachText.length * CHAR_PX, breachRight, 10, [flagged.length > 0 ? flagBox : null, windowBox].flatMap((box) => (box ? [box] : [])))

  return (
    <article id={metricAnchor(metric.key)} className="scroll-mt-24">
      <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-start">
        <div>
          <h3 className="text-base font-semibold text-ink">{metric.label}</h3>
          <p className="mt-1 text-sm text-ink-muted">{metric.description}</p>
        </div>
        {showPastForecast ? null : <div className="shrink-0 sm:text-right">
          <p className="eyebrow">{latest}</p>
          <p className="mt-1 text-2xl font-light tabular-nums text-ink">{formatValue(statistics.current)} <span className="text-sm text-ink-muted">{metric.unit}</span></p>
          {chance !== undefined ? (
            <StatusBadge tone={chance >= flagScore ? 'warning' : 'neutral'} className="mt-1">
              {Math.round(chance * 100)}% chance of a sustained breach within 4 h
            </StatusBadge>
          ) : null}
          {recurrence ? <p className="mt-1 max-w-sm text-xs text-ink-muted">{recurrence}</p> : null}
          {note ? <p className="mt-1 max-w-sm text-xs text-ink-muted">{note}</p> : null}
        </div>}
      </div>

      <div ref={box} className="mt-6 w-full min-w-0">
        <svg width={chartWidth} height={height} viewBox={`0 0 ${chartWidth} ${height}`} className="block h-auto max-w-full" role="img" aria-labelledby={titleId}>
          <title id={titleId}>{`${metric.label} for the selected machine over ${period}${steps.length > 0 ? (showPastForecast ? ', and the forecast made when the warning was raised' : ', and forecast for the next 12 hours') : ''}`}</title>
          {yTicks.map((value, index) => {
            const y = yOf(value)
            return <g key={index}><line x1={chartBounds.left} x2={chartBounds.left + plotWidth} y1={y} y2={y} className={index === 0 ? 'stroke-ink' : 'stroke-rule'} strokeWidth="1" /><text x={chartBounds.left - 9} y={y + 4} textAnchor="end" className="fill-ink-muted text-xs">{value.toFixed(statistics.axis.decimals)}</text></g>
          })}
          {xTicks.map((tick) => <text key={tick.x} x={tick.x} y={height - 10} textAnchor={tick.anchor} className="fill-ink-muted text-xs">{tick.text}</text>)}
          {flagged.length > 0 ? (
            <g>
              {runs.map((run) => {
                const left = xOf(run.start)
                const right = Math.min(plotRight, xOf(run.end + BUCKET_MS))
                return <rect key={run.start} x={left - 1} y={chartBounds.top} width={Math.max(2, right - left + 1)} height={plotHeight} className="fill-chart-anomaly-region" />
              })}
              {flagged.map((t) => <line key={t} x1={xOf(t)} x2={xOf(t)} y1={chartBounds.top} y2={chartBounds.top + plotHeight} className="stroke-chart-highlight" strokeWidth="1" />)}
              <text x={flagStart} y={flagBox.y} textAnchor={flagEndsRight ? 'end' : 'start'} className="fill-red-ink text-xs">{flagText}</text>
            </g>
          ) : null}
          {steps.length > 0 ? (
            <g>
              {showPastForecast ? null : <line x1={currentPoint.x} x2={currentPoint.x} y1={chartBounds.top} y2={chartBounds.top + plotHeight} className="stroke-rule" strokeWidth="1" />}
              <path d={bandPath} className="fill-chart-band" />
              {showWindow ? <rect x={currentPoint.x} y={chartBounds.top} width={Math.max(0, windowEnd - currentPoint.x)} height={plotHeight} className="fill-chart-window" /> : null}
              <path d={medianPath} fill="none" className="stroke-ink-muted" strokeWidth="1.5" strokeDasharray="4 3" vectorEffect="non-scaling-stroke" />
            </g>
          ) : null}
          {/* The readings after the forecast, so a past forecast (an episode's warning) never covers them. */}
          <path d={linePath} fill="none" className="stroke-chart-line" strokeWidth="1.5" vectorEffect="non-scaling-stroke" />
          {threshold !== null ? (
            <g>
              <line x1={chartBounds.left} x2={chartBounds.left + plotWidth} y1={yOf(threshold)} y2={yOf(threshold)} className="stroke-warning" strokeWidth="1.5" strokeDasharray="1 3" strokeLinecap="round" />
              <text x={breachRight} y={breachY} textAnchor="end" className="fill-warning stroke-canvas text-xs" style={{ paintOrder: 'stroke', strokeWidth: 3, strokeLinejoin: 'round' }}>{breachText}</text>
            </g>
          ) : null}
          {showWindow && windowText ? <text x={windowText.x} y={chartBounds.top - 6} className="fill-ink-muted text-xs">{windowText.text}</text> : null}
          <circle cx={currentPoint.x} cy={currentPoint.y} r="3" className="fill-chart-line" />
        </svg>
      </div>

      {steps.length > 0 || flagged.length > 0 ? (
        <p className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-ink-muted">
          <span className="flex items-center gap-1.5"><span className="h-0.5 w-4 bg-chart-line" aria-hidden="true" />{steps.length > 0 && !showPastForecast ? 'Last 24 h' : 'Readings'}</span>
          {steps.length > 0 ? (
            <>
              <span className="flex items-center gap-1.5"><span className="h-2.5 w-4 bg-chart-band" aria-hidden="true" />Forecast, 10th–90th percentile</span>
              <span className="flex items-center gap-1.5"><span className="h-0.5 w-4 border-t-2 border-dashed border-ink-muted" aria-hidden="true" />Forecast median</span>
              {showWindow ? <span className="flex items-center gap-1.5"><span className="h-2.5 w-4 bg-chart-window" aria-hidden="true" />Warning window, {windowH} h</span> : null}
            </>
          ) : null}
          {flagged.length > 0 ? <span className="flex items-center gap-1.5"><span className="h-2.5 w-4 bg-chart-anomaly-region" aria-hidden="true" />Buckets the models flagged</span> : null}
          {threshold !== null ? <span className="flex items-center gap-1.5"><span className="h-0.5 w-4 border-t-2 border-dotted border-warning" aria-hidden="true" />Breach line</span> : null}
        </p>
      ) : null}

      <dl className="mt-4 grid grid-cols-3 border-t border-rule pt-4 text-sm">
        <div><dt className="text-ink-muted">Low</dt><dd className="mt-1 font-semibold text-ink">{formatValue(statistics.minimum)} {metric.unit}</dd></div>
        <div className="border-x border-rule px-4"><dt className="text-ink-muted">Average</dt><dd className="mt-1 font-semibold text-ink">{formatValue(statistics.average)} {metric.unit}</dd></div>
        <div className="text-right"><dt className="text-ink-muted">High</dt><dd className="mt-1 font-semibold text-ink">{formatValue(statistics.maximum)} {metric.unit}</dd></div>
      </dl>
    </article>
  )
}
