// The incident page's "Predicted?" table: per metric, how many forecast alerts there were and what followed them.
// Import-free so node --test can load it.

type EpisodeLike = { metric: string; outcome: 'pending' | 'predicted' | 'not_predicted' | 'no_breach' }

export type RecordRow = {
  metric: string
  /** Forecast alerts raised: those a breach followed, those it did not, and those still inside their window. */
  alerts: number
  breached: number
  noBreach: number
  /** Alerts still inside their window: neither outcome is known yet. */
  waiting: number
  /** Breaches the forecast raised no alert for beforehand. */
  missed: number
}

const empty = (metric: string): RecordRow => ({ metric, alerts: 0, breached: 0, noBreach: 0, waiting: 0, missed: 0 })

/** One row per metric, in first-seen order, and the total across them. */
export function forecastRecord(episodes: EpisodeLike[]): { rows: RecordRow[]; total: RecordRow } {
  const byMetric = new Map<string, RecordRow>()
  const total = empty('All metrics')
  for (const { metric, outcome } of episodes) {
    const row = byMetric.get(metric) ?? empty(metric)
    byMetric.set(metric, row)
    for (const target of [row, total]) {
      if (outcome === 'not_predicted') target.missed += 1
      else {
        target.alerts += 1
        if (outcome === 'predicted') target.breached += 1
        else if (outcome === 'no_breach') target.noBreach += 1
        else target.waiting += 1
      }
    }
  }
  return { rows: [...byMetric.values()], total }
}
