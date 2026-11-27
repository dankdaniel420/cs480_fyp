import { CircleCheck } from 'lucide-react'
import { useCallback } from 'react'
import { Link } from 'react-router-dom'
import { POLL_INTERVAL_MS, usePolledData } from '../../shared/lib/UsePolledData'
import { formatNumber } from '../../shared/lib/Utils'
import { PageHeader } from '../../shared/ui/PageHeader'
import { Banner } from '../../shared/ui/Banner'
import { StatBlock } from '../../shared/ui/StatBlock'
import { EmptyState, ErrorState, LoadingState } from '../../shared/ui/States'
import { useCan } from '../auth/AuthStore'
import { fetchIncidents, fetchLabelQueue } from '../judge/JudgeApi'
import { waitingText } from '../judge/Queue'
import { fetchLatest } from '../metrics/DataApi'
import { ActiveAlertsPanel } from './components/ActiveAlertsPanel'
import { AlertVolumeChart } from './components/AlertVolumeChart'
import { FleetHealthPanel } from './components/FleetHealthPanel'
import { SimulateIncidentPanel } from './components/SimulateIncidentPanel'
import { BreachScenarioPanel } from './components/BreachScenarioPanel'
import { HOSTS_ANCHOR, HostPressureTable } from './components/HostPressureTable'
import { RiskOutlookPanel } from './components/RiskOutlookPanel'
import { countByStatus } from './FleetStatus'
import { useNow } from '../../shared/lib/UseNow'
import { needsOwner } from '../judge/Snooze'
import { isFresh } from '../handover/Handover'
import { fetchHandovers } from '../handover/HandoverApi'
import { useFormatTime } from '../../shared/lib/UseFormatTime'

export function DashboardPage() {
  const now = useNow()
  const readings = usePolledData(fetchLatest, POLL_INTERVAL_MS)
  const incidents = usePolledData(useCallback(() => fetchIncidents('open'), []), POLL_INTERVAL_MS)
  // A reminder only for people who can label; a failed read just leaves it out.
  const canLabel = useCan('alerts:feedback')
  const labelQueue = usePolledData(useCallback(() => (canLabel ? fetchLabelQueue(1) : Promise.resolve(null)), [canLabel]), POLL_INTERVAL_MS, String(canLabel))
  const needLabel = waitingText(labelQueue.data?.waiting ?? 0)
  // The last shift's note, while it is under 24 hours old; a failed read just leaves the line out.
  const formatTime = useFormatTime()
  const handover = usePolledData(useCallback(() => fetchHandovers(1), []), POLL_INTERVAL_MS)
  const latestHandover = handover.data?.find((h) => isFresh(h.created_at, now))

  const error = readings.error ?? incidents.error
  const rows = readings.data ?? []
  const confirmed = (incidents.data ?? []).filter((incident) => incident.severity === 'confirmed')
  // Confirmed and nobody on it yet: the thing an operator must act on first.
  // A snoozed host's incident stays an open incident and its host stays in the health counts; it just isn't asking for an owner.
  const unowned = confirmed.filter((incident) => needsOwner(incident, now))
  const alertingHosts = new Set(confirmed.map((incident) => incident.host))
  // An open alert outranks a fine CPU reading, so the stats agree with the Needs action banner.
  const counts = countByStatus(rows, alertingHosts)
  const problems = [
    unowned.length > 0 ? `${unowned.length} confirmed alert${unowned.length === 1 ? '' : 's'} with no owner` : null,
    counts.critical > 0 ? `${counts.critical} host${counts.critical === 1 ? '' : 's'} at critical CPU (90%+)` : null,
  ].filter((problem) => problem !== null)

  const metrics = [
    { label: 'Monitored hosts', value: formatNumber(rows.length), detail: `${new Set(rows.map((row) => row.site)).size} sites reporting` },
    { label: 'Healthy hosts', value: formatNumber(counts.healthy), detail: 'Within CPU thresholds, no open alert' },
    // Every host over the warning line, critical ones included, so a host at 95% never reads as zero.
    // When there are any, the tile jumps to the host table, which lists every one of them first.
    {
      label: 'Needs attention',
      value: formatNumber(counts.attention + counts.critical),
      detail: `CPU at or above 80% or an open alert · ${formatNumber(counts.critical)} critical (90%+)`,
      tone: counts.critical > 0 ? 'critical' : counts.attention > 0 ? 'warning' : undefined,
      href: counts.attention + counts.critical > 0 ? `#${HOSTS_ANCHOR}` : undefined,
    },
    {
      label: 'Open incidents',
      value: formatNumber(confirmed.length),
      detail: unowned.length > 0 ? `${formatNumber(unowned.length)} with no owner` : 'Confirmed and still open',
      tone: unowned.length > 0 ? 'critical' : confirmed.length > 0 ? 'warning' : undefined,
      href: confirmed.length > 0 ? '#active-alerts' : undefined,
    },
  ] as const

  return (
    <div className="space-y-8">
      <PageHeader
        section="Infrastructure operations"
        title="System reliability"
        description="Monitor server and machine health, respond to active incidents, and identify likely failures before they interrupt critical services."
        actions={
          rows.length > 0 && incidents.data !== null && problems.length === 0 ? (
            <p className="flex items-center gap-2 text-sm font-semibold text-positive">
              <CircleCheck aria-hidden="true" size={16} strokeWidth={1.5} />
              All clear: no unowned alerts, no hosts critical
            </p>
          ) : null
        }
      />

      {needLabel ? (
        <p className="text-sm">
          <Link className="font-semibold text-ink underline hover:text-ink-hover" to="/judge?status=needs-label">{needLabel}</Link>
        </p>
      ) : null}

      {latestHandover ? (
        <p className="text-sm">
          <Link className="font-semibold text-ink underline hover:text-ink-hover" to="/handover">
            Handover from {latestHandover.by_name}, {formatTime(latestHandover.created_at)} · alert time
          </Link>
        </p>
      ) : null}

      {error ? (
        <ErrorState
          message={error}
          hint="The data or judge service may be starting up or unreachable."
          onRetry={() => {
            void readings.reload()
            void incidents.reload()
          }}
        />
      ) : null}

      {problems.length > 0 ? (
        <Banner
          tone="critical"
          label="Needs action"
          title={`Needs action: ${problems.join(' · ')}`}
          action={unowned.length > 0 ? <a className="text-sm font-semibold text-ink underline hover:text-ink-hover" href="#active-alerts">Review alerts</a> : null}
        >
          {unowned.length > 0 ? (
              <p>
                {unowned.slice(0, 5).map((incident, index) => (
                  <span key={incident.id}>
                    {index > 0 ? ', ' : null}
                    <Link className="font-semibold text-ink hover:underline" to={`/judge/incidents/${incident.id}`}>{incident.host}</Link>
                  </span>
                ))}
                {unowned.length > 5 ? ` and ${unowned.length - 5} more` : null}
              </p>
          ) : null}
        </Banner>
      ) : null}

      {readings.data === null && !error ? <LoadingState label="Loading fleet status…" skeleton="stats" slowHint="The data service is slow to respond." /> : null}

      {readings.data !== null && rows.length === 0 ? (
        <EmptyState
          title="No hosts reporting"
          description="Fleet status appears here once the ingestion pipeline publishes metrics."
        />
      ) : null}

      {rows.length > 0 ? (
        <>
          <section className="grid grid-cols-2 gap-8 lg:grid-cols-4" aria-label="Infrastructure summary">
            {metrics.map((metric) => <StatBlock {...metric} key={metric.label} />)}
          </section>
          <RiskOutlookPanel newestReading={rows.reduce<string | null>((newest, row) => (newest === null || row.time > newest ? row.time : newest), null)} />
          <div className="grid gap-8 xl:grid-cols-[1.35fr_1fr]">
            <FleetHealthPanel readings={rows} alertingHosts={alertingHosts} />
            <ActiveAlertsPanel incidents={incidents.data ?? []} onChanged={() => void incidents.reload()} />
          </div>
          <HostPressureTable readings={rows} alertingHosts={alertingHosts} />
        </>
      ) : null}

      <SimulateIncidentPanel />

      <BreachScenarioPanel />

      <AlertVolumeChart />
    </div>
  )
}
