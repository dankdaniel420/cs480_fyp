import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useFormatTime } from '../../shared/lib/UseFormatTime'
import { formatNumber } from '../../shared/lib/Utils'
import { usePolledData } from '../../shared/lib/UsePolledData'
import { PageHeader } from '../../shared/ui/PageHeader'
import { StatusBadge } from '../../shared/ui/StatusBadge'
import { EmptyState, ErrorState, LoadingState } from '../../shared/ui/States'
import { fetchVerdicts } from '../judge/JudgeApi'
import { SimulatedBadge } from '../judge/components/SimulatedBadge'
import { fetchHostMetrics } from '../metrics/DataApi'
import { metricDefinitions } from '../metrics/data/MetricDefinitions'
import { FULL_AFTER_BUCKETS, WINDOW_MS, alertsAfter, alertsBefore, metricRows, scoreSummary, splitWindows } from './BeforeAfter'
import { fetchInjections, fetchScores } from './DemoApi'

const LIVE_POLL_MS = 30_000
const DONE_POLL_MS = 300_000

const fmt = (value: number | null) => (value === null ? null : formatNumber(Number(value.toPrecision(4))))
const line = (ratio: number | null) => (ratio === null ? 'no score' : `${ratio.toFixed(1)}× line`)
const labelOf = (key: string) => {
  const definition = metricDefinitions.find((item) => item.key === key)
  return definition ? `${definition.label} (${definition.unit})` : key
}

/** Demo-only: what an injected incident changed on its host, before vs after the injected bucket. */
export function BeforeAfterPage() {
  const { id = '' } = useParams()
  const formatTime = useFormatTime()
  const [live, setLive] = useState(true)
  const interval = live ? LIVE_POLL_MS : DONE_POLL_MS

  // Only the poll speed follows `live`. Keying on it would drop the data each time it changes, and with no data the
  // page reads as live again, so it would flip forever (React error #301).
  const injections = usePolledData(fetchInjections, interval)
  const injection = injections.data?.find((item) => item.id === id)
  const host = injection?.host ?? ''
  const bucket = injection?.bucket ?? null
  const since = bucket ? new Date(Date.parse(bucket) - WINDOW_MS).toISOString() : ''
  const until = bucket ? new Date(Date.parse(bucket) + WINDOW_MS).toISOString() : ''
  const rangeKey = `${host}|${bucket}`

  const metrics = usePolledData(() => (since ? fetchHostMetrics(host, { since, until }) : Promise.resolve(null)), interval, rangeKey)
  const scores = usePolledData(() => (since ? fetchScores(host, since, until) : Promise.resolve(null)), interval, rangeKey)
  const verdicts = usePolledData(() => fetchVerdicts(200), interval)

  const afterCount = bucket && metrics.data ? splitWindows(metrics.data.points, (point) => point._time, bucket).after.length : 0
  const nowLive = !bucket || afterCount < FULL_AFTER_BUCKETS
  if (nowLive !== live) setLive(nowLive)

  const header = (extra?: { subtitle?: string }) => (
    <PageHeader
      section="Demo mode"
      title={<span className="flex flex-wrap items-center gap-3">Before and after {injection ? <SimulatedBadge simulated /> : null}</span>}
      meta={extra?.subtitle}
    />
  )

  if (injections.data === null) {
    return (
      <div className="space-y-8">
        {header()}
        {injections.error ? <ErrorState message={injections.error} onRetry={() => void injections.reload()} /> : <LoadingState label="Loading the injection…" skeleton="table" slowHint="The demo service is slow to respond." />}
      </div>
    )
  }
  if (!injection) {
    return (
      <div className="space-y-8">
        {header()}
        <EmptyState title="Injection not found" description="Demo mode may be off, or the injection is no longer in the recent list." />
      </div>
    )
  }

  const subtitle = `${injection.host} · ${injection.scenario}${bucket ? ` · injected bucket ${formatTime(bucket)}` : ''}`
  if (!bucket) {
    return (
      <div className="space-y-8">
        {header({ subtitle })}
        <EmptyState title="Waiting for delivery" description="The injection is queued and lands on the next pull. This page refreshes on its own." />
      </div>
    )
  }

  const rows = metricRows(metrics.data?.points ?? [], bucket, Object.keys(injection.values))
  const score = scoreSummary(scores.data ?? [], bucket)
  const alerts = verdicts.data ?? []
  const afterAlerts = alertsAfter(injection.id, alerts)
  const beforeAlerts = alertsBefore(injection.host, injection.requested_at, alerts)

  return (
    <div className="space-y-8">
      {header({ subtitle })}
      <p className="text-xs text-ink-muted">
        Before: the 2 hours up to the injected bucket. After: the injected bucket and the 2 hours from it, {afterCount} of {FULL_AFTER_BUCKETS} buckets so far.
      </p>

      <section aria-label="Metrics" className="space-y-4">
        <h2 className="text-base font-semibold text-ink">Metrics</h2>
        {metrics.error ? <ErrorState message={metrics.error} onRetry={() => void metrics.reload()} /> : null}
        {metrics.data === null && !metrics.error ? <LoadingState label="Loading metrics…" skeleton="table" slowHint="The data service is slow to respond." /> : null}
        {metrics.data ? (
          <table className="data-table">
            <thead>
              <tr><th>Metric</th><th className="text-right">Before (mean)</th><th className="text-right">After (injected bucket)</th><th className="text-right">Change</th></tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.key} className={row.highlighted ? 'font-semibold text-ink' : 'text-ink-muted'}>
                  <td>
                    {row.highlighted ? <StatusBadge tone="warning">{labelOf(row.key)}</StatusBadge> : labelOf(row.key)}
                  </td>
                  <td className="text-right tabular-nums">{fmt(row.before) ?? 'no reading'}</td>
                  <td className="text-right tabular-nums">{fmt(row.after) ?? 'no reading'}</td>
                  <td className="text-right tabular-nums">{row.change === null ? '—' : `${row.change > 0 ? '+' : ''}${fmt(row.change)}`}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : null}
      </section>

      <section aria-label="Detection score" className="space-y-4 border-t border-rule pt-6">
        <h2 className="text-base font-semibold text-ink">Detection score</h2>
        {scores.error ? <ErrorState message={scores.error} onRetry={() => void scores.reload()} /> : null}
        {scores.data === null && !scores.error ? <LoadingState label="Loading detection scores…" slowHint="The detection service is slow to respond." /> : null}
        {scores.data ? (
          <dl className="grid grid-cols-[160px_1fr]">
            <dt className="border-b border-rule py-2 text-ink-muted">Before (highest)</dt>
            <dd className="border-b border-rule py-2 tabular-nums">{line(score.before)}</dd>
            <dt className="border-b border-rule py-2 text-ink-muted">After (injected bucket)</dt>
            <dd className="border-b border-rule py-2 font-semibold tabular-nums">
              {line(score.after)} {score.crossed ? <StatusBadge className="ml-3" tone="critical">Crossed the alarm line</StatusBadge> : null}
            </dd>
          </dl>
        ) : null}
      </section>

      <section aria-label="Alerts" className="space-y-4 border-t border-rule pt-6">
        <h2 className="text-base font-semibold text-ink">Alerts</h2>
        {verdicts.error ? <ErrorState message={verdicts.error} onRetry={() => void verdicts.reload()} /> : null}
        {verdicts.data === null && !verdicts.error ? <LoadingState label="Loading alerts…" slowHint="The judge service is slow to respond." /> : null}
        {verdicts.data ? (
          <div className="grid gap-8 md:grid-cols-2">
            <AlertList title="Before" empty="No alerts" alerts={beforeAlerts} />
            <AlertList title="After" empty="No alerts yet" alerts={afterAlerts} />
          </div>
        ) : null}
      </section>
    </div>
  )
}

function AlertList({ title, empty, alerts }: { title: string; empty: string; alerts: Awaited<ReturnType<typeof fetchVerdicts>> }) {
  return (
    <div>
      <p className="eyebrow">{title}</p>
      {alerts.length === 0 ? (
        <p className="mt-2 text-sm text-ink-muted">{empty}</p>
      ) : (
        <ul className="mt-2 divide-y divide-rule">
          {alerts.map((alert) => (
            <li className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm" key={alert.id}>
              <Link className="font-semibold text-ink hover:underline" to={`/judge/${alert.id}`}>
                <StatusBadge tone={alert.verdict === 'confirmed' ? 'critical' : 'warning'}>{alert.verdict === 'confirmed' ? 'Confirmed' : 'Inconclusive'}</StatusBadge>
              </Link>
              <span className="capitalize text-ink-muted">{alert.source_service}</span>
              <span className="tabular-nums text-ink-muted">{alert.score === null ? 'no score' : alert.score.toFixed(2)}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
