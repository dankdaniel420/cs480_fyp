import { Clock3, RefreshCw } from 'lucide-react'
import { useCallback, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { POLL_INTERVAL_MS, usePolledData } from '../../shared/lib/UsePolledData'
import { Banner } from '../../shared/ui/Banner'
import { Button } from '../../shared/ui/Button'
import { PageHeader } from '../../shared/ui/PageHeader'
import { EmptyState, ErrorState, LoadingState } from '../../shared/ui/States'
import { useFormatTime } from '../../shared/lib/UseFormatTime'
import { SearchSelect } from '../../shared/ui/SearchSelect'
import { fetchIncidents } from '../judge/JudgeApi'
import { fetchHostMetrics, fetchHosts } from './DataApi'
import { fetchLatestForecast } from './ForecastApi'
import { ForecastSummary } from './components/ForecastSummary'
import { MetricGroups } from './components/MetricGroups'
import { currentForecast, noForecastReason } from './data/Forecast'

export function MetricsPage() {
  const formatTime = useFormatTime()
  // The host lives in the URL (?host=), so an alert can link straight to it and a view can be shared.
  const [params, setParams] = useSearchParams()
  const chosenMachine = params.get('host') ?? ''
  const setChosenMachine = (host: string) => setParams({ host }, { replace: true })
  const hosts = usePolledData(fetchHosts, POLL_INTERVAL_MS)

  // Open incidents, so the picker and the page say which hosts are in trouble. Quiet on failure, like the forecast.
  const incidents = usePolledData(useCallback(() => fetchIncidents('open'), []), POLL_INTERVAL_MS)
  const alerting = new Set((incidents.data ?? []).filter((incident) => incident.severity === 'confirmed').map((incident) => incident.host))

  const machines = hosts.data?.map((entry) => entry.host) ?? []
  const machineOptions = machines.map((machine) => ({ value: machine, label: alerting.has(machine) ? `${machine} · open alert` : machine }))
  // Default to the first host the service reports, without an effect to set it.
  const selectedMachine = chosenMachine || machines[0] || ''
  const hostIncident = (incidents.data ?? []).find((incident) => incident.host === selectedMachine)

  // Keyed on the host: picking a different machine re-fetches at once rather
  // than showing the previous host's series until the next poll.
  const series = usePolledData(
    useCallback(
      () => (selectedMachine ? fetchHostMetrics(selectedMachine) : Promise.resolve(null)),
      [selectedMachine],
    ),
    POLL_INTERVAL_MS,
    selectedMachine,
  )

  // The same host's newest forecast, from the judge. Its failure is
  // shown quietly: the history charts don't depend on it.
  const forecasts = usePolledData(
    useCallback(
      () => (selectedMachine ? fetchLatestForecast(selectedMachine) : Promise.resolve(null)),
      [selectedMachine],
    ),
    POLL_INTERVAL_MS,
    selectedMachine,
  )

  const error = hosts.error ?? series.error
  const points = series.data?.points ?? []
  const hostForecast = currentForecast(forecasts.data, selectedMachine, points.at(-1)?._time)

  const [refreshing, setRefreshing] = useState(false)
  const refresh = async () => {
    setRefreshing(true)
    await Promise.all([hosts.reload(), series.reload(), forecasts.reload()])
    setRefreshing(false)
  }
  const retry = () => void refresh()

  // Two different times: when this page last fetched, and how recent the data
  // itself is. With a replayed export the second can be months in the past.
  const refreshedAt = series.updatedAt ?? hosts.updatedAt
  const newestReading = hosts.data?.[0]?.last_seen

  return (
    <div className="space-y-8">
      <PageHeader
        section="Infrastructure monitoring"
        title="Machine metrics"
        description={
          <p>
            Compare the 24-hour performance profile of each monitored machine, sampled on the
            platform's 15-minute grid.
          </p>
        }
        actions={
          <>
          <dl className="mr-2 text-right text-xs text-ink-muted">
            <div>
              <dt className="inline">Refreshed </dt>
              <dd className="inline font-semibold text-ink">
                {refreshedAt ? formatTime(refreshedAt, 'time') : '—'}
              </dd>
            </div>
            {newestReading ? (
              <div className="mt-1">
                <dt className="inline">Newest reading </dt>
                <dd className="inline font-semibold text-ink">{formatTime(newestReading)}</dd>
              </div>
            ) : null}
          </dl>
          <Button variant="secondary" onClick={retry} disabled={refreshing}>
            <RefreshCw aria-hidden="true" size={16} strokeWidth={1.5} />
            {refreshing ? 'Refreshing…' : 'Refresh'}
          </Button>
          </>
        }
      />

      {error ? (
        <ErrorState
          message={error}
          hint="The data service may be starting up or unreachable."
          onRetry={retry}
        />
      ) : null}

      {hosts.data === null && !error ? <LoadingState label="Loading hosts…" slowHint="The data service is slow to respond." /> : null}

      {hosts.data !== null && machines.length === 0 ? (
        <EmptyState
          title="No hosts reporting"
          description="Machines appear here once the ingestion pipeline publishes their metrics."
        />
      ) : null}

      {machines.length > 0 ? (
        <section
          aria-labelledby="machine-selection-heading"
        >
          <div className="flex flex-col gap-5 lg:flex-row lg:items-end lg:justify-between">
            <div className="w-full max-w-xl">
              <p id="machine-selection-heading" className="text-sm font-semibold text-ink">
                Machine
              </p>
              <p className="mt-1 text-sm text-ink-muted">
                Choose a host to load its individual metric series.
              </p>
              <div className="mt-3">
                <SearchSelect
                  label="Select machine"
                  className="font-semibold"
                  value={selectedMachine}
                  onChange={setChosenMachine}
                  options={machineOptions}
                />
              </div>
            </div>
            <p className="flex items-center gap-2 text-sm text-ink-muted lg:justify-end">
              <Clock3 aria-hidden="true" size={16} strokeWidth={1.5} />
              24 hours · 15-minute cadence · 12-hour forecast
            </p>
          </div>
          <div className="mt-6 space-y-4 text-sm">
            {hostIncident ? (
              <Banner
                tone={hostIncident.severity === 'confirmed' ? 'critical' : 'warning'}
                label="Open alert"
                title={`${hostIncident.severity === 'confirmed' ? 'Confirmed' : 'Inconclusive'} alert open on this host`}
                action={<Link className="text-sm font-semibold text-ink underline hover:text-ink-hover" to={`/judge/incidents/${hostIncident.id}`}>Open incident</Link>}
              >
                Flagged {hostIncident.flag_count}× by <span className="capitalize">{hostIncident.sources.join(', ')}</span> · peak {hostIncident.peak_score.toFixed(2)}
                {' · '}
                {hostIncident.acknowledgement ? `owned by ${hostIncident.acknowledgement.by_name}` : <span className="font-semibold text-ink">no owner</span>}
              </Banner>
            ) : null}
            <ForecastSummary
              loading={forecasts.updatedAt === null && !forecasts.error}
              error={forecasts.error}
              willBreach={hostForecast?.will_breach}
              breachingMetrics={hostForecast?.breaching_metrics ?? []}
              horizon={hostForecast?.horizon_h ?? 4}
              noForecast={noForecastReason(forecasts.data, selectedMachine, points.at(-1)?._time, formatTime)}
            />
          </div>
        </section>
      ) : null}

      {machines.length > 0 && series.data === null && !error ? (
        <LoadingState label="Loading metrics…" slowHint="The data service is slow to respond." />
      ) : null}

      {series.data !== null && points.length === 0 ? (
        <EmptyState
          title="No samples in this window"
          description={`${selectedMachine} has not reported any metrics in the last 24 hours.`}
        />
      ) : null}

      {points.length > 0 ? (
        <MetricGroups points={points} forecast={hostForecast} />
      ) : null}
    </div>
  )
}
