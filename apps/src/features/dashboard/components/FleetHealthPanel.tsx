import { Activity } from 'lucide-react'
import { Progress } from 'radix-ui'
import { formatNumber } from '../../../shared/lib/Utils'
import type { LatestReading } from '../../metrics/DataApi'
import { countByStatus } from '../FleetStatus'

export function FleetHealthPanel({ readings, alertingHosts }: { readings: LatestReading[]; alertingHosts: ReadonlySet<string> }) {
  const counts = countByStatus(readings, alertingHosts)
  const total = readings.length || 1
  const segments = [
    { label: 'Healthy', value: counts.healthy, indicator: 'bg-positive' },
    { label: 'Needs attention', value: counts.attention, indicator: 'bg-warning' },
    { label: 'Critical', value: counts.critical, indicator: 'bg-critical' },
    // Only when it happens: a host whose newest bucket had no CPU reading.
    ...(counts.unknown > 0 ? [{ label: 'No CPU reading', value: counts.unknown, indicator: 'bg-info' }] : []),
  ]
  // Same counts as the Overview tiles: an open alert is never "healthy" or "stable".
  const alerting = alertingHosts.size
  const state = counts.critical > 0
    ? { label: 'Degraded', color: 'text-critical' }
    : alerting > 0
      ? { label: `${alerting} host${alerting === 1 ? '' : 's'} alerting`, color: 'text-critical' }
      : { label: 'Stable', color: 'text-positive' }

  return (
    <section>
      <div>
        <p className="eyebrow">Fleet health</p>
        <h2 className="mt-1 text-xl font-semibold text-ink">{formatNumber(readings.length)} monitored assets</h2>
      </div>

      <div className="mt-7 flex items-end justify-between border-b border-rule pb-6">
        <div>
          <p className="text-sm text-ink-muted">Hosts healthy</p>
          <p className="mt-1 text-[40px] leading-[48px] font-light tabular-nums text-ink">{formatNumber(counts.healthy)} of {formatNumber(readings.length)}</p>
        </div>
        <div className={`flex items-center gap-2 text-sm font-semibold ${state.color}`}>
          <Activity aria-hidden="true" size={16} strokeWidth={1.5} />
          {state.label}
        </div>
      </div>

      <div className="mt-6 space-y-5">
        {segments.map((segment) => (
          <div key={segment.label}>
            <div className="mb-2 flex items-center justify-between text-sm">
              <span className="text-ink-muted">{segment.label}</span>
              <span className="font-semibold tabular-nums text-ink">{formatNumber(segment.value)}</span>
            </div>
            <Progress.Root className="h-1 overflow-hidden bg-panel" value={(segment.value / total) * 100} aria-label={`${segment.label}: ${segment.value}`}>
              <Progress.Indicator className={`h-full ${segment.indicator}`} style={{ width: `${(segment.value / total) * 100}%` }} />
            </Progress.Root>
          </div>
        ))}
      </div>
    </section>
  )
}
