// Flagged buckets on a metrics chart: shaded where the models flagged, not across the quiet time between flags.
// Import-free so node --test can load it.

/** The readings' cadence: each flag is about one 15-minute bucket. */
export const BUCKET_MS = 15 * 60_000

/** A stretch of flagged buckets with no unflagged bucket between them. `end` is the last flagged bucket's time. */
export type FlagRun = { start: number; end: number; count: number }

/**
 * Flag times (ms) as runs: the same bucket counts once, and a flag in the bucket right after the last one extends the
 * run. Two flags 10 hours apart are two runs, so the 10 hours between them are not drawn as flagged.
 */
export function flagRuns(times: number[], bucketMs = BUCKET_MS): FlagRun[] {
  const sorted = [...new Set(times)].sort((a, b) => a - b)
  const runs: FlagRun[] = []
  for (const t of sorted) {
    const last = runs.at(-1)
    if (last && t - last.end <= bucketMs) {
      last.end = t
      last.count += 1
    } else {
      runs.push({ start: t, end: t, count: 1 })
    }
  }
  return runs
}

const MAX_LISTED = 3

/**
 * The label above the shading: "flagged 21:00", "flagged 21:00–22:30" for one run, "flagged 21:00, 07:00" for a few,
 * and "flagged 5 times, 21:00–07:00" when listing them would not fit.
 */
export function flagLabel(runs: FlagRun[], format: (t: number) => string): string {
  if (runs.length === 0) return ''
  const run = ({ start, end }: FlagRun) => (start === end ? format(start) : `${format(start)}–${format(end)}`)
  if (runs.length <= MAX_LISTED) return `flagged ${runs.map(run).join(', ')}`
  const flags = runs.reduce((total, r) => total + r.count, 0)
  return `flagged ${flags} times, ${format(runs[0].start)}–${format(runs.at(-1)!.end)}`
}
