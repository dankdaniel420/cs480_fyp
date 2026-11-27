// What a candidate confirm line would have done, and what a saved one did: sums over the judge's score bins and the
// sentences about them. Import-free so node --test can load it.
//
// The judge's rule is `score >= line`, and bin `i` holds scores in [i/100, (i+1)/100), so a line with two decimals
// splits the bins exactly: bins at or above `round(line * 100)` are confirmed.

export type Counts = { real: number; false_alarm: number; breach_followed: number; unknown: number }

export type ScoreBin = Counts & { bin: number }

export type ScoreHistogram = {
  clock: 'alert'
  from_date: string
  to_date: string
  source: string | null
  host: string | null
  policy_version: number
  current: number
  incidents: number
  unscored: number
  excluded_hosts: number
  bins: ScoreBin[]
}

export type ImpactCounts = { confirmed: number; real: number; false_alarm: number; breach_followed: number }

export type PolicyImpact = {
  version: number
  changed_at: string
  window_hours: number
  complete: boolean
  followed_hours: number
  from: { version: number; confirm_threshold: number } | null
  to: { version: number; confirm_threshold: number }
  unscored: number
  same_alerts: { before: ImpactCounts; after: ImpactCounts } | null
  what_followed: { before: ImpactCounts; after: ImpactCounts } | null
}

export const CLASSES = ['real', 'false_alarm', 'breach_followed', 'unknown'] as const
export type TruthClass = (typeof CLASSES)[number]

/** Words for each class, in the order the page lists them. "Inferred" is said wherever a breach stands in for a label. */
export const CLASS_LABEL: Record<TruthClass, string> = {
  real: 'Labelled real incident',
  false_alarm: 'Labelled false alarm',
  breach_followed: 'Breach followed (inferred)',
  unknown: 'Not labelled yet',
}

/** Fewer than this many labelled incidents is too few to read a pattern from. */
export const FEW_LABELS = 10

const none = (): Counts => ({ real: 0, false_alarm: 0, breach_followed: 0, unknown: 0 })

export const total = (c: Counts) => c.real + c.false_alarm + c.breach_followed + c.unknown

/** The bin a line starts at: a line is two decimals, so this is exact. */
export const lineBin = (line: number) => Math.round(line * 100)

/** Counts over the bins from `from` up to, not including, `to`. */
export function between(bins: ScoreBin[], from: number, to: number): Counts {
  const sum = none()
  for (const b of bins) {
    if (b.bin < from || b.bin >= to) continue
    for (const k of CLASSES) sum[k] += b[k]
  }
  return sum
}

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`

/** The four counts after "N more/fewer confirmed alerts:", false alarms first, a breach always called inferred. */
function classes(c: Counts): string {
  return [
    plural(c.false_alarm, 'labelled false alarm', 'labelled false alarms'),
    plural(c.real, 'labelled real incident', 'labelled real incidents'),
    `${c.breach_followed} where a breach followed (inferred)`,
    `${c.unknown} not labelled yet`,
  ].join(', ')
}

/** How many labelled real incidents a candidate line would stop confirming. */
export function missedReal(bins: ScoreBin[], current: number, candidate: number): number {
  return between(bins, lineBin(current), lineBin(candidate)).real
}

/**
 * What the candidate line would have done to this window's incidents, from counts alone:
 * "4 fewer confirmed alerts: 3 labelled false alarms, 0 labelled real incidents, 1 where a breach followed (inferred), 0 not labelled yet."
 * A real incident that would be missed leads the sentence.
 */
export function whatIfText(bins: ScoreBin[], current: number, candidate: number): string {
  const [from, to] = [lineBin(current), lineBin(candidate)]
  if (from === to) return 'No change.'
  const moved = between(bins, Math.min(from, to), Math.max(from, to))
  const n = total(moved)
  const head = `${n} ${to > from ? 'fewer' : 'more'} confirmed ${n === 1 ? 'alert' : 'alerts'}: ${classes(moved)}.`
  const missed = to > from ? moved.real : 0
  return missed > 0 ? `Would miss ${plural(missed, 'incident', 'incidents')} an operator called real. ${head}` : head
}

/** The editor's text as a line the judge could take, or null when it holds something else. */
export function candidateLine(value: string): number | null {
  const line = Number(value)
  return value.trim() !== '' && line > 0 && line < 1 ? line : null
}

/** What the save confirm repeats: the what-if sentence, naming the model when it is about one model's scores. */
export function confirmSentence(histogram: ScoreHistogram | null, candidate: number | null, source: string): string | null {
  if (!histogram || candidate === null) return null
  const text = whatIfText(histogram.bins, histogram.current, candidate)
  return source === 'all' ? text : `For ${source} alone: ${text}`
}

/** What the window holds, in counts: how few labels the bars rest on is the first thing to say. */
export function windowText(h: ScoreHistogram): string {
  const all = between(h.bins, 0, 100)
  const labelled = all.real + all.false_alarm
  const head = `${plural(h.incidents, 'incident', 'incidents')} in the last 28 days: ${all.real} labelled real, ${all.false_alarm} labelled false alarm, ${all.breach_followed} where a breach followed (inferred), ${all.unknown} not labelled yet.`
  if (h.incidents === 0) return 'No incident has a stored score in the last 28 days.'
  if (labelled === 0) return `${head} None is labelled yet, so the bars cannot tell a false alarm from a real incident.`
  if (labelled < FEW_LABELS) return `${head} Only ${plural(labelled, 'incident is', 'incidents are')} labelled: read the bars as a sketch, not a measure.`
  return head
}

/** The limits spec W6 asks the page to state, as sentences. */
export function limitsText(source: string | null, excludedHosts: number, unscored: number): string[] {
  const floor =
    source === 'forecasting'
      ? 'Forecasting sends the judge nothing below 0.50, so lowering the line below that changes nothing.'
      : source === 'detection'
        ? 'Detection sends the judge nothing below its own alarm line, so lowering the line below that changes nothing.'
        : 'A model sends the judge nothing below its own flag level (forecasting under 0.50, detection under its alarm line), so lowering the line below those changes nothing.'
  const lines = [floor, 'This is the past: the next 28 days will not look the same. An incident stays in the list either way; the line only decides confirmed or inconclusive.']
  if (excludedHosts > 0) lines.push(`${plural(excludedHosts, 'host has its own line and is', 'hosts have their own line and are')} left out: the global line does not move them.`)
  if (unscored > 0) lines.push(`${plural(unscored, 'incident has', 'incidents have')} no stored score (it is from before scores were kept) and is left out.`)
  return lines
}

export type Group = { from: number; to: number; counts: Counts; total: number }

/** The bins in groups of `size` (five: 0.05 wide), every group present so the axis has no gaps. */
export function groups(bins: ScoreBin[], size = 5): Group[] {
  return Array.from({ length: 100 / size }, (_, g) => {
    const counts = between(bins, g * size, (g + 1) * size)
    return { from: g * size, to: (g + 1) * size, counts, total: total(counts) }
  })
}

/** A count axis from 0: round whole-number ticks, at most four steps, the top tick at or above `max`. */
export function countAxis(max: number): { max: number; ticks: number[] } {
  const step = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000].find((s) => Math.ceil(Math.max(max, 1) / s) <= 4) ?? 1000
  const top = Math.ceil(Math.max(max, 1) / step) * step
  return { max: top, ticks: Array.from({ length: top / step + 1 }, (_, i) => i * step) }
}

/** "2 d 4 h", "6 h": hours as people say them. */
export function ageText(hours: number): string {
  const d = Math.floor(hours / 24)
  const h = hours % 24
  return d > 0 ? `${d} d ${h} h` : `${h} h`
}

const arrow = (label: string, a: number, b: number) => `${label} ${a} → ${b}`

/** "7 confirmed → 3 confirmed · labelled false alarms 3 → 0 · labelled real incidents 2 → 2 · breach followed (inferred) 2 → 1" */
function change(a: ImpactCounts, b: ImpactCounts): string {
  return [
    `${a.confirmed} confirmed → ${b.confirmed} confirmed`,
    arrow('labelled false alarms', a.false_alarm, b.false_alarm),
    arrow('labelled real incidents', a.real, b.real),
    arrow('breach followed (inferred)', a.breach_followed, b.breach_followed),
  ].join(' · ')
}

function counts(c: ImpactCounts): string {
  return `${c.confirmed} confirmed · ${c.false_alarm} labelled false alarms · ${c.real} labelled real incidents · ${c.breach_followed} breach followed (inferred)`
}

export type ImpactLine = { title: string; text: string }

const DAY_HOURS = 24

/** The two lines under a threshold version, or one line saying why there are none. Counts only, never a percentage. */
export function impactLines(impact: PolicyImpact): ImpactLine[] {
  if (!impact.from || !impact.same_alerts || !impact.what_followed) return [{ title: 'Before and after', text: 'No earlier version to compare.' }]
  const line = `${impact.from.confirm_threshold.toFixed(2)} → ${impact.to.confirm_threshold.toFixed(2)}`
  const span = ageText(impact.window_hours)
  const same: ImpactLine = {
    title: `Same alerts, both lines (${line})`,
    text:
      impact.window_hours < DAY_HOURS
        ? `Too soon to compare: the earlier version was in force for ${span}.`
        : `The ${span} before the change, judged at each line: ${change(impact.same_alerts.before, impact.same_alerts.after)}${impact.unscored > 0 ? ` (${plural(impact.unscored, 'incident', 'incidents')} with no stored score left out)` : ''}`,
  }
  const so = impact.complete ? '' : ` so far (${ageText(impact.followed_hours)})`
  const followed: ImpactLine = {
    title: 'What followed',
    text:
      impact.followed_hours < DAY_HOURS
        ? `Too soon to compare: the new line has been in force for ${ageText(impact.followed_hours)}.`
        : `The ${span} before: ${counts(impact.what_followed.before)}. After${so}: ${counts(impact.what_followed.after)}. This also moves with what the feed sent, so it is not a measure of the change.`,
  }
  return [same, followed]
}
