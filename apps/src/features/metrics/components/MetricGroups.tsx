import type { MetricsDataPoint } from '../DataApi'
import type { ForecastRecord } from '../ForecastApi'
import { metricDefinitions } from '../data/MetricDefinitions'
import { MetricsChart } from './MetricsChart'

const metricGroups = ['Compute', 'Memory', 'Storage I/O'] as const

type Props = {
  points: MetricsDataPoint[]
  forecast: ForecastRecord | undefined
  /** Leave out metrics with no readings in the window, for pages that only want what the host reports. */
  hideEmpty?: boolean
  /** Data times of flagged buckets, marked on every chart. */
  marks?: string[]
  /** What the window covers, in words; the last 24 hours by default. */
  period?: string
  /** Caption of each chart's corner figure; "Latest" by default. */
  latest?: string
}

/** One host's metric charts, grouped, each with its forecast when there is one. */
export function MetricGroups({ points, forecast, hideEmpty = false, marks, period, latest }: Props) {
  const reported = (key: string) => points.some((point) => point[key as keyof typeof point] !== undefined)
  return metricGroups.map((group) => {
    const groupMetrics = metricDefinitions.filter((metric) => metric.group === group && (!hideEmpty || reported(metric.key)))
    if (groupMetrics.length === 0) return null
    const headingId = `${group.toLowerCase().replace(/\s/g, '-')}-heading`
    const title = group === 'Storage I/O' ? 'Storage and I/O throughput' : `${group} performance`

    return (
      <section key={group} aria-labelledby={headingId} className="border-t border-rule pt-6">
        <div className="mb-4">
          <p className="eyebrow">{group}</p>
          <h2 id={headingId} className="mt-1 text-xl font-semibold text-ink">
            {title}
          </h2>
        </div>
        <div className="grid gap-8 xl:grid-cols-2">
          {groupMetrics.map((metric) => (
            <MetricsChart
              key={metric.key}
              data={points}
              metric={metric}
              forecast={forecast?.metrics.find((entry) => entry.metric === metric.key)}
              flagScore={forecast?.flag_score}
              windowH={forecast?.horizon_h}
              marks={marks}
              period={period}
              latest={latest}
            />
          ))}
        </div>
      </section>
    )
  })
}
