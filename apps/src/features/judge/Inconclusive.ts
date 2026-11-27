// What an operator needs to decide an inconclusive incident, which gets no
// root-cause analysis. Import-free so it runs under node --test.

type Thresholds = { confirm_threshold: number; host_overrides: Record<string, number> }

const sourceList = new Intl.ListFormat('en-GB', { type: 'conjunction' })

/**
 * "Peak score 0.62, under the 0.80 confirm threshold. Flagged by forecasting only."
 * The judge confirms at or above the host's threshold (its override, else the
 * global), so an inconclusive incident's peak sat under it when it was judged.
 */
export function whyUnsure(incident: { host: string; peak_score: number; sources: string[] }, policy: Thresholds | null): string {
  const peak = `Peak score ${incident.peak_score.toFixed(2)}`
  const threshold = policy ? (policy.host_overrides[incident.host] ?? policy.confirm_threshold) : null
  const score =
    threshold === null
      ? `${peak}.`
      : incident.peak_score < threshold
        ? `${peak}, under the ${threshold.toFixed(2)} confirm threshold.`
        : // The threshold has been lowered since it was judged.
          `${peak}, judged under an earlier threshold; it is ${threshold.toFixed(2)} now.`
  const sources = incident.sources.length === 1 ? `${incident.sources[0]} only` : sourceList.format(incident.sources)
  return `${score} Flagged by ${sources}.`
}

/** The host's other incidents, newest first as the list already comes, at most `limit`. */
export function recentOnHost<T extends { id: string; host: string }>(incidents: T[] | null, current: { id: string; host: string }, limit = 5): T[] {
  return (incidents ?? []).filter((entry) => entry.host === current.host && entry.id !== current.id).slice(0, limit)
}
