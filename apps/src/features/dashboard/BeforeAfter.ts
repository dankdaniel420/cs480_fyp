// Pure logic for the demo before/after view; no imports so node's test runner loads it directly.

export const WINDOW_MS = 2 * 60 * 60 * 1000
/** A full after window: the injected bucket plus eight more on the 15-minute grid. */
export const FULL_AFTER_BUCKETS = 9
const FLAT_FLOOR = 1e-9

export type Reading = { _time: string; [metric: string]: string | number | undefined }
export type Score = { time: string; ratio: number; score: number; simulated: boolean }

const ms = (iso: string) => Date.parse(iso)
const num = (value: unknown): number | null => (typeof value === 'number' && Number.isFinite(value) ? value : null)

/** before = [bucket - 2 h, bucket); after = [bucket, bucket + 2 h]. Both oldest first. */
export function splitWindows<T>(items: T[], timeOf: (item: T) => string, bucket: string): { before: T[]; after: T[] } {
  const at = ms(bucket)
  const sorted = [...items].sort((a, b) => ms(timeOf(a)) - ms(timeOf(b)))
  return {
    before: sorted.filter((item) => ms(timeOf(item)) >= at - WINDOW_MS && ms(timeOf(item)) < at),
    after: sorted.filter((item) => ms(timeOf(item)) >= at && ms(timeOf(item)) <= at + WINDOW_MS),
  }
}

export function meanStd(values: number[]): { mean: number; std: number } | null {
  if (values.length === 0) return null
  const mean = values.reduce((sum, value) => sum + value, 0) / values.length
  return { mean, std: Math.sqrt(values.reduce((sum, value) => sum + (value - mean) ** 2, 0) / values.length) }
}

export type MetricRow = { key: string; before: number | null; after: number | null; change: number | null; highlighted: boolean }

/** One row per metric. Highlighted when the injection set it, or it jumped by more than 2 standard deviations of the before window. */
export function metricRows(points: Reading[], bucket: string, injected: string[]): MetricRow[] {
  const { before, after } = splitWindows(points, (point) => point._time, bucket)
  const first = after.find((point) => ms(point._time) === ms(bucket))
  const keys = new Set(injected)
  for (const point of [...before, ...after]) for (const key of Object.keys(point)) if (key !== '_time') keys.add(key)
  return [...keys].map((key) => {
    const stats = meanStd(before.map((point) => num(point[key])).filter((value): value is number => value !== null))
    const afterValue = first ? num(first[key]) : null
    const change = stats && afterValue !== null ? afterValue - stats.mean : null
    const jumped = stats !== null && change !== null && Math.abs(change) > 2 * Math.max(stats.std, FLAT_FLOOR)
    return { key, before: stats?.mean ?? null, after: afterValue, change, highlighted: jumped || injected.includes(key) }
  })
}

export type ScoreSummary = { before: number | null; after: number | null; crossed: boolean }

/** Before = max ratio in the before window, after = ratio at the injected bucket; crossed when before <= 1 < after. */
export function scoreSummary(scores: Score[], bucket: string): ScoreSummary {
  const { before, after } = splitWindows(scores, (score) => score.time, bucket)
  const prior = before.length ? Math.max(...before.map((score) => score.ratio)) : null
  const injectedScore = after.find((score) => ms(score.time) === ms(bucket))?.ratio ?? null
  return { before: prior, after: injectedScore, crossed: prior !== null && injectedScore !== null && prior <= 1 && injectedScore > 1 }
}

type Alert = { host: string; source_id: string; created_at: string }

/** The injection's own verdicts, matched on `inject-<id>`. */
export const alertsAfter = <A extends Alert>(id: string, alerts: A[]): A[] => alerts.filter((alert) => alert.source_id.includes(`inject-${id}`))

/** Verdicts for the host raised in the 2 hours of wall-clock time before the injection was requested. */
export function alertsBefore<A extends Alert>(host: string, requestedAt: string, alerts: A[]): A[] {
  const at = ms(requestedAt)
  return alerts.filter((alert) => alert.host === host && ms(alert.created_at) < at && ms(alert.created_at) >= at - WINDOW_MS)
}

/** `inject-<id>.csv` anywhere in a source_id gives the injection id. */
export function injectionIdOf(sourceId: string): string | null {
  return /inject-([^/:.\s]+)\.csv/.exec(sourceId)?.[1] ?? null
}
