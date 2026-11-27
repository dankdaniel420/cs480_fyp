// The report's plain-language figures. Import-light so node --test can load it.
import { duration } from '../dashboard/Outlook.ts'
import { MIN_RATED } from '../models/TrackRecord.ts'

/** A percentage needs at least this many in its denominator; below it the page shows counts. */
export const MIN_SAMPLE = MIN_RATED

/** "3 of 4" while the sample is small, "75% (9 of 12)" from MIN_SAMPLE up, "—" with nothing to count. */
export function share(part: number, whole: number): string {
  if (whole === 0) return '—'
  return whole >= MIN_SAMPLE ? `${Math.round((part / whole) * 100)}% (${part} of ${whole})` : `${part} of ${whole}`
}

/** Chart 1's title: what was warned of, as a label and its count; no percentage below MIN_SAMPLE. */
export function warnedTitle({ breaches, predicted }: { breaches: number; predicted: number }): string {
  return breaches === 0 ? 'No breaches in this period' : `Breaches warned of: ${share(predicted, breaches)}`
}

/** Chart 3's title: breaches with at least an hour of warning, out of all breaches. */
export function leadTitle({ breaches, lead_60_plus }: { breaches: number; lead_60_plus: number }): string {
  return breaches === 0 ? 'No breaches in this period' : `Breaches with at least 1 h of warning: ${share(lead_60_plus, breaches)}`
}

/** Chart 5's title: the false-alarm share among the alerts anyone labelled, or why there is none. */
export function judgedTitle({ confirmed, labelled, labelled_false }: { confirmed: number; labelled: number; labelled_false: number }): string {
  if (confirmed === 0) return 'No confirmed alerts in this period'
  if (labelled === 0) return `No confirmed alert has been labelled (0 of ${confirmed}), so the false-alarm share is not known`
  return `False alarms among labelled alerts: ${share(labelled_false, labelled)}`
}

/** Chart 6's title: how many confirmed alerts someone acknowledged. */
export function pickedUpTitle({ confirmed, acknowledged }: { confirmed: number; acknowledged: number }): string {
  return confirmed === 0 ? 'No confirmed alerts in this period' : `Confirmed alerts acknowledged: ${share(acknowledged, confirmed)}`
}

type Counts = {
  confirmed: number
  labelled: number
  labelled_false: number
  acknowledged: number
  median_ack_minutes: number | null
  closed_unowned: number
  open_unowned: number
}

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`

function labelledClause({ labelled, labelled_false }: Counts): string {
  if (labelled === 0) return 'none labelled'
  const were = labelled === 1 ? 'was' : 'were'
  if (labelled_false === 0) return `${labelled} ${were} labelled, none a false alarm`
  return `${labelled} ${were} labelled, ${labelled_false} of them ${labelled_false === 1 ? 'a false alarm' : 'false alarms'}`
}

/** "under 1 min" for a median that rounds to nothing, else "6 min", "1 h 30 min". */
export const minutesText = (minutes: number) => (minutes === 0 ? 'under 1 min' : duration(minutes))

/** The same for a big number in a tile, where "under 1 min" would wrap at 40 px: "<1 min". */
export const minutesShort = (minutes: number) => (minutes === 0 ? '<1 min' : duration(minutes))

/**
 * A table cell for a median over `count` things. From MIN_SAMPLE up it is the bare median; below it the count
 * goes with it in brackets, so a median of two is never read as a typical figure.
 */
export function medianCell(median: number | null, count: number): string {
  if (median === null) return '—'
  return count >= MIN_SAMPLE ? minutesText(median) : `${minutesText(median)} (${count})`
}

/** The sentence about acknowledgement: the bare median from MIN_SAMPLE up, otherwise "2 acknowledged, median under 1 min". */
function acknowledgedSentence({ acknowledged, median_ack_minutes }: Counts): string {
  if (median_ack_minutes === null) return 'None was acknowledged.'
  return acknowledged >= MIN_SAMPLE
    ? `Median time to acknowledge was ${minutesText(median_ack_minutes)}.`
    : `${acknowledged} acknowledged, median ${minutesText(median_ack_minutes)}.`
}

function alertSentences(totals: Counts): string[] {
  if (totals.confirmed === 0) return ['No confirmed alerts in this period.']
  const sentences = [`${plural(totals.confirmed, 'alert', 'alerts')} ${totals.confirmed === 1 ? 'was' : 'were'} confirmed; ${labelledClause(totals)}.`]
  sentences.push(acknowledgedSentence(totals))
  const closed = totals.closed_unowned
  const open = totals.open_unowned
  const alerts = (n: number) => plural(n, 'confirmed alert', 'confirmed alerts')
  if (closed > 0 && open > 0) sentences.push(`${alerts(closed)} closed with no owner and ${open} ${open === 1 ? 'is' : 'are'} open with no owner.`)
  else if (closed > 0) sentences.push(`${alerts(closed)} closed with no owner.`)
  else if (open > 0) sentences.push(`${alerts(open)} ${open === 1 ? 'is' : 'are'} open with no owner.`)
  return sentences
}

export type PredictionCounts = { breaches: number; predicted: number; median_lead_minutes: number | null; no_breach: number }

function predictionSentences({ breaches, predicted, median_lead_minutes, no_breach }: PredictionCounts): string[] {
  const sentences = [
    breaches === 0
      ? 'No breaches in this period.'
      : `Sentinel warned of ${predicted} of ${breaches} ${breaches === 1 ? 'breach before it happened' : 'breaches before they happened'}` +
        `${median_lead_minutes === null ? '' : `, a median of ${duration(median_lead_minutes)} ahead`}.`,
  ]
  if (no_breach > 0) sentences.push(`${plural(no_breach, 'warning', 'warnings')} did not lead to a breach.`)
  return sentences
}

/**
 * The paragraph that opens the report. The prediction sentences come first, from data time; `prediction` is null
 * when the judge has no prediction figures, and then only the alert sentences are written.
 */
export function headline(totals: Counts, prediction: PredictionCounts | null = null): string {
  if (prediction && prediction.breaches === 0 && prediction.no_breach === 0 && totals.confirmed === 0) {
    return 'No breaches and no confirmed alerts in this period.'
  }
  return [...(prediction ? predictionSentences(prediction) : []), ...alertSentences(totals)].join(' ')
}

export type Change = { text: string; verdict: 'better' | 'worse' | 'same' | null }

const MINUS = '−'

/**
 * How a figure moved since the previous period: "+1", "−30 min", "+5 points", in words
 * "better" or "worse" when `goodWhen` says which way is good (null: no verdict).
 */
export function delta(now: number | null, before: number | null, kind: 'count' | 'minutes' | 'points', goodWhen: 'up' | 'down' | null): Change {
  if (before === null) return { text: 'No earlier period to compare', verdict: null }
  if (now === null) return { text: '—', verdict: null }
  const change = now - before
  if (change === 0) return { text: 'No change', verdict: goodWhen ? 'same' : null }
  const unit = kind === 'minutes' ? ' min' : kind === 'points' ? ' points' : ''
  const text = `${change > 0 ? '+' : MINUS}${Math.abs(change)}${unit}`
  if (!goodWhen) return { text, verdict: null }
  return { text, verdict: (change > 0) === (goodWhen === 'up') ? 'better' : 'worse' }
}

/** The change in a share, in points once both periods are big enough to be a percentage; otherwise in counts. */
export function shareDelta(now: { part: number; whole: number }, before: { part: number; whole: number } | null, goodWhen: 'up' | 'down'): Change {
  if (before && now.whole >= MIN_SAMPLE && before.whole >= MIN_SAMPLE) {
    return delta(Math.round((now.part / now.whole) * 100), Math.round((before.part / before.whole) * 100), 'points', goodWhen)
  }
  return delta(now.part, before ? before.part : null, 'count', goodWhen)
}

export type FixedLine = { breach_host_days: number; alert_host_days: number | null }

/**
 * The "against a fixed-line monitor" block, in data time. A fixed line alerts when a reading crosses it, which is what
 * a recorded breach is, so each breach host-day is an alert it would have sent with no warning. Makes no claim about outages.
 */
export function fixedLineSentences(baseline: FixedLine, predicted: number, leadMinutesTotal: number): string[] {
  const days = (n: number) => plural(n, 'host-day', 'host-days')
  const first =
    baseline.breach_host_days === 0
      ? 'No breaches in this period, so a fixed-line monitor would not have alerted.'
      : `A fixed line would have alerted on ${days(baseline.breach_host_days)}, each at the moment of breach.`
  const raised = baseline.alert_host_days === null ? '' : `raised a confirmed alert on ${days(baseline.alert_host_days)}`
  const warning = predicted === 0 ? '' : `gave ${duration(leadMinutesTotal)} of warning across ${plural(predicted, 'breach', 'breaches')}`
  const sentinel = [raised, warning].filter(Boolean).join(', and ')
  return [first, ...(sentinel ? [`Sentinel ${sentinel}.`] : []), 'Sentinel does not record whether a breach became an outage.']
}
