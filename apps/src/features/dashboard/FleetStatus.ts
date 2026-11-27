// Just what the status needs, so this stays import-free and testable under node --test.
type HostReading = { host: string; values: { Avg_CPU?: number } }

// The pipeline's own CPU thresholds (gradient_boosted_risk.config.THRESHOLDS):
// >80% sustained is a warning, >90% is critical.
export const CPU_WARNING = 80
export const CPU_CRITICAL = 90

// 'unknown': the host's newest bucket carried no CPU reading (real exports have
// gaps), so it can be neither cleared as healthy nor flagged.
export type HostStatus = 'healthy' | 'attention' | 'critical' | 'unknown'

export function statusOf(reading: HostReading): HostStatus {
  const cpu = reading.values.Avg_CPU
  if (cpu === undefined) return 'unknown'
  if (cpu >= CPU_CRITICAL) return 'critical'
  if (cpu >= CPU_WARNING) return 'attention'
  return 'healthy'
}

/** `alerting`: hosts with a confirmed alert open. Their CPU may be fine, but they need attention, never "healthy". */
export function hostStatus(reading: HostReading, alerting: ReadonlySet<string> = new Set()): HostStatus {
  const cpu = statusOf(reading)
  return cpu === 'healthy' && alerting.has(reading.host) ? 'attention' : cpu
}

/** The hosts the Overview's "Needs attention" tile counts: attention or critical. */
export function needsAttention(status: HostStatus) {
  return status === 'attention' || status === 'critical'
}

export function countByStatus(readings: HostReading[], alerting: ReadonlySet<string> = new Set()): Record<HostStatus, number> {
  return readings.reduce(
    (counts, reading) => {
      const status = hostStatus(reading, alerting)
      return { ...counts, [status]: counts[status] + 1 }
    },
    { healthy: 0, attention: 0, critical: 0, unknown: 0 },
  )
}

const statusRank: Record<HostStatus, number> = { critical: 0, attention: 1, healthy: 2, unknown: 3 }

/**
 * The host table's rows: every host that needs attention (critical first), then the
 * busiest of the rest by CPU, up to `fill` rows. Never cuts a host that needs attention,
 * so the "Needs attention" tile can link here and find all of them.
 */
export function pressureRows<T extends HostReading>(readings: T[], alerting: ReadonlySet<string> = new Set(), fill = 6): T[] {
  // Hosts without a CPU reading rank last.
  const cpu = (entry: T) => entry.values.Avg_CPU ?? -1
  const ranked = [...readings].sort(
    (a, b) => statusRank[hostStatus(a, alerting)] - statusRank[hostStatus(b, alerting)] || cpu(b) - cpu(a),
  )
  const flagged = ranked.filter((entry) => needsAttention(hostStatus(entry, alerting))).length
  return ranked.slice(0, Math.max(fill, flagged))
}
