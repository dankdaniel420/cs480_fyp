import { Link } from 'react-router-dom'
import { StatusBadge, type StatusTone } from '../../../shared/ui/StatusBadge'
import type { LatestReading } from '../../metrics/DataApi'
import { CPU_CRITICAL, CPU_WARNING, hostStatus, pressureRows } from '../FleetStatus'

const statusTone: Record<string, StatusTone> = { critical: 'critical', attention: 'warning', healthy: 'positive', unknown: 'neutral' }

const statusLabel = { critical: 'Critical', attention: 'Attention', healthy: 'Healthy', unknown: 'No CPU reading' }

// A metric the host's newest bucket didn't carry shows as a dash, not a crash.
function formatted(value: number | undefined, digits: number, suffix = '') {
  return value === undefined ? '—' : `${value.toFixed(digits)}${suffix}`
}

/** The Overview's "Needs attention" tile links here, so every host it counts is listed. */
export const HOSTS_ANCHOR = 'hosts-attention'

export function HostPressureTable({ readings, alertingHosts }: { readings: LatestReading[]; alertingHosts: Set<string> }) {
  const ranked = pressureRows(readings, alertingHosts)

  return (
    <section aria-label="Hosts under most pressure" className="scroll-mt-24" id={HOSTS_ANCHOR}>
      <div>
        <p className="eyebrow">Current load</p>
        <h2 className="mt-1 text-xl font-semibold text-ink">Hosts under most pressure</h2>
        <p className="mt-2 text-sm text-ink-muted">Hosts that need attention first, then the busiest by CPU in the newest 15-minute bucket. Warning at {CPU_WARNING}%, critical at {CPU_CRITICAL}%.</p>
      </div>

      {ranked.length === 0 ? (
        <p className="mt-6 text-sm text-ink-muted">No readings yet.</p>
      ) : (
        <table className="data-table mt-6">
          <thead>
            <tr>
              <th scope="col">Host</th>
              <th scope="col">Site</th>
              <th className="text-right" scope="col">CPU</th>
              <th className="text-right" scope="col">Load</th>
              <th className="text-right" scope="col">Memory</th>
              <th scope="col">Status</th>
            </tr>
          </thead>
          <tbody>
            {ranked.map((reading) => {
              // Same rule as the tiles: an open alert makes a host "Attention" whatever its CPU.
              const status = hostStatus(reading, alertingHosts)
              return (
                <tr key={reading.host}>
                  <td className="font-semibold">
                    <Link
                      className="cursor-pointer text-ink hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring"
                      to={`/metrics?host=${encodeURIComponent(reading.host)}`}
                    >
                      {reading.host}
                    </Link>
                    {alertingHosts.has(reading.host) ? <StatusBadge className="ml-2" tone="critical">Open alert</StatusBadge> : null}
                  </td>
                  <td className="text-ink-muted">{reading.site}</td>
                  <td className="text-right">{formatted(reading.values.Avg_CPU, 1, '%')}</td>
                  <td className="text-right">{formatted(reading.values.LoadAvg, 2)}</td>
                  <td className="text-right">{formatted(reading.values.memUsedPct, 1, '%')}</td>
                  <td><StatusBadge tone={statusTone[status]}>{statusLabel[status]}</StatusBadge></td>
                </tr>
              )
            })}
          </tbody>
        </table>
      )}
    </section>
  )
}
