// Plain-English readings of the model's numbers. Import-free so node --test can load it.

type Counts = { tp: number; fp: number; fn: number; tn: number; recall: number | null; fpr: number | null }

/** Fewer ratings than this and a percentage says more than the data does. */
export const MIN_RATED = 10

const pct = (v: number, digits = 1) => `${(v * 100).toFixed(digits)}%`

/** "Catches 93 of every 100 real problems. About 1 in 2 alerts is a false alarm. False-positive rate 1.0% (target ≤ 5%)." */
export function trackRecordSummary(s: Counts, maxFpr: number): string {
  const parts: string[] = []
  if (s.recall !== null) parts.push(`Catches ${Math.round(s.recall * 100)} of every 100 real problems.`)
  const flagged = s.tp + s.fp
  if (flagged > 0) {
    const falseShare = s.fp / flagged
    parts.push(falseShare === 0 ? 'No alerts were false alarms.' : `About 1 in ${Math.max(1, Math.round(1 / falseShare))} alerts is a false alarm.`)
  }
  if (s.fpr !== null) parts.push(`False-positive rate ${pct(s.fpr)} (target ≤ ${pct(maxFpr, 0)}).`)
  return parts.join(' ')
}

/** "1 of 45 RCAs rated", then the percentage only once enough are rated. */
export function ratingHeadline(rated: number, total: number, accuracy: number | null): string {
  const sample = `${rated} of ${total} RCAs rated`
  return rated >= MIN_RATED && accuracy !== null ? `${sample} · ${Math.round(accuracy * 100)}% right` : sample
}

/** The percentage for one table row, a dash while the whole sample is too small. */
export function ratingPct(rated: number, accuracy: number | null): string {
  return rated >= MIN_RATED && accuracy !== null ? `${Math.round(accuracy * 100)}%` : '—'
}
