import { Banner } from '../../../shared/ui/Banner'
import { ErrorState, LoadingState } from '../../../shared/ui/States'
import { StatusBadge } from '../../../shared/ui/StatusBadge'
import { metricAnchor, metricDefinitions } from '../data/MetricDefinitions'

export type ForecastSummaryProps = {
  loading: boolean
  error: string | null
  willBreach: boolean | undefined
  breachingMetrics: string[]
  horizon: number
  /** Shown when there is no current forecast to call: why not (see noForecastReason). */
  noForecast: string | null
}

/** The host's overall forecast call under the machine picker: a banner when it forecasts a breach, one quiet line otherwise. */
export function ForecastSummary({ loading, error, willBreach, breachingMetrics, horizon, noForecast }: ForecastSummaryProps) {
  if (error) return <ErrorState message="Forecast unavailable." hint={error} />
  if (loading) return <LoadingState label="Loading the forecast…" slowHint="The forecasting service is slow to respond." />
  if (willBreach === undefined) return <p className="max-w-xl text-ink-muted">{noForecast}</p>
  const label = (key: string) => metricDefinitions.find((metric) => metric.key === key)?.label ?? key
  return willBreach ? (
    <Banner tone="warning" label="Breach forecast" title={`Sustained breach forecast within ${horizon} h`}>
      {breachingMetrics.map((key, index) => (
        <span key={key}>
          {index > 0 ? ', ' : null}
          <a href={`#${metricAnchor(key)}`} className="cursor-pointer font-semibold text-ink underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring">{label(key)}</a>
        </span>
      ))}
    </Banner>
  ) : (
    <StatusBadge tone="positive" className="text-sm">
      No sustained breach forecast in the next {horizon} h
    </StatusBadge>
  )
}
