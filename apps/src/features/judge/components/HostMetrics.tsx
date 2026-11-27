import { useState } from 'react'
import { useFormatTime } from '../../../shared/lib/UseFormatTime'
import { cn } from '../../../shared/lib/Utils'
import { POLL_INTERVAL_MS, usePolledData } from '../../../shared/lib/UsePolledData'
import { EmptyState, ErrorState, LoadingState } from '../../../shared/ui/States'
import { fetchHostMetrics } from '../../metrics/DataApi'
import { fetchLatestForecast } from '../../metrics/ForecastApi'
import { ForecastSummary } from '../../metrics/components/ForecastSummary'
import { MetricGroups } from '../../metrics/components/MetricGroups'
import { currentForecast, noForecastReason } from '../../metrics/data/Forecast'
import { incidentWindow, latestLabel, type MetricsView, metricsView, tooOldMessage } from '../IncidentWindow'

type Props = {
  host: string
  /** Data times of the flagged buckets, earliest and latest; null when the flags carry none. */
  firstObserved: string | null
  lastObserved: string | null
  /** Every flag's data time, marked on the charts. */
  marks: string[]
  /** The host's newest reading (data time), where the window is cut. */
  newest: string | undefined
}

const views: { view: MetricsView; label: string }[] = [
  { view: 'incident', label: 'At the time of the incident' },
  { view: 'now', label: 'Now' },
]

/** The host's charts, by default as they were around the flagged buckets; "Now" is the last 24 hours and the forecast. */
export function HostMetrics({ host, firstObserved, lastObserved, marks, newest }: Props) {
  const formatTime = useFormatTime()
  const [chosen, setChosen] = useState<MetricsView | null>(null)
  const span = firstObserved && lastObserved ? incidentWindow(firstObserved, lastObserved, newest) : null
  const view = metricsView(chosen, span !== null)
  const past = view === 'incident' && span ? span : null
  const since = past?.since ?? ''
  const until = past?.until ?? ''
  const key = `${host}|${since}|${until}`

  // A past window that the readings have moved beyond can't change: fetch it once.
  const series = usePolledData(
    async () => ({ key, metrics: await fetchHostMetrics(host, since ? { since, until } : undefined) }),
    past && !past.open ? 0 : POLL_INTERVAL_MS,
    key,
  )
  // Forecasts made at the time aren't stored, so only "Now" has one.
  const forecast = usePolledData(
    () => (since ? Promise.resolve(null) : fetchLatestForecast(host)),
    since ? 0 : POLL_INTERVAL_MS,
    `${host}|${since}`,
  )
  // Until the switched-to window arrives, show nothing rather than the other view's readings.
  const metrics = series.data?.key === key ? series.data.metrics : null
  const points = metrics?.points ?? []
  const hostForecast = past ? undefined : currentForecast(forecast.data, host, points.at(-1)?._time)
  const period = past ? 'this window' : 'the last 24 hours'

  return (
    <section className="space-y-8" aria-label="Host metrics">
      <div className="flex flex-col justify-between gap-3 border-t border-rule pt-6 md:flex-row md:items-center">
        <div>
          <p className="eyebrow">Machine</p>
          <h2 className="mt-1 text-base font-semibold text-ink">
            {host}: {past ? 'at the time of the incident' : 'last 24 hours and forecast'}
          </h2>
          {past ? (
            <p className="mt-1 text-sm text-ink-muted">
              {formatTime(past.since)} to {formatTime(past.shownUntil)}, data time. Forecasts made at the time aren't stored, so none is shown.
            </p>
          ) : span ? null : (
            <p className="mt-1 text-sm text-ink-muted">Alerts recorded before flags carried their data time can only be shown as they are now.</p>
          )}
        </div>
        <div className="flex flex-col gap-3 text-sm md:items-end">
          {span ? (
            <div className="flex gap-2" role="group" aria-label="Which readings">
              {views.map(({ view: option, label }) => (
                <button
                  key={option}
                  type="button"
                  aria-pressed={view === option}
                  onClick={() => setChosen(option)}
                  className={cn(
                    'h-8 cursor-pointer whitespace-nowrap rounded-sm border px-3 text-sm font-semibold focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring',
                    view === option ? 'border-ink bg-panel text-ink' : 'border-line text-ink-muted hover:bg-panel hover:text-ink',
                  )}
                >
                  {label}
                </button>
              ))}
            </div>
          ) : null}
          {past ? null : (
            <ForecastSummary
              loading={forecast.updatedAt === null && !forecast.error}
              error={forecast.error}
              willBreach={hostForecast?.will_breach}
              breachingMetrics={hostForecast?.breaching_metrics ?? []}
              horizon={hostForecast?.horizon_h ?? 4}
              noForecast={noForecastReason(forecast.data, host, points.at(-1)?._time, formatTime)}
            />
          )}
        </div>
      </div>
      {series.error ? <ErrorState message={series.error} hint="The data service may be starting up or unreachable." onRetry={() => void series.reload()} /> : null}
      {metrics === null && !series.error ? <LoadingState label="Loading metrics…" slowHint="The data service is slow to respond." /> : null}
      {metrics !== null && points.length === 0 ? (
        <EmptyState
          title="No samples in this window"
          description={(past && tooOldMessage(past.until, metrics.retained_since)) || `${host} has not reported any metrics in ${period}.`}
        />
      ) : null}
      {points.length > 0 ? <MetricGroups points={points} forecast={hostForecast} marks={marks} period={period} latest={latestLabel(past)} hideEmpty /> : null}
    </section>
  )
}
