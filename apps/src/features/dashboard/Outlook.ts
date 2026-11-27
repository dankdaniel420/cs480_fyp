// Pure helpers for the risk outlook panel; no imports so node's test runner loads it directly.
// The judge ranks the rows (GET /outlook); this only words them.

export type OutlookRow = {
  host: string
  metric: string
  /** breaching: the readings are already over the line. likely: the forecast says they will be. */
  state: 'likely' | 'breaching'
  chance: number
  threshold: number
  /** The highest forecast median inside the horizon; null when no step falls inside it. */
  peak: number | null
  /** Data time the forecast first reaches the line: by its median, or by its 90th percentile ("upper"). */
  expected_at: string | null
  expected_basis: 'median' | 'upper' | null
  /** Since when the readings have been in a sustained breach (data time). */
  breached_since: string | null
  /** How many of the last 16 readings are at or over the line, and where the chance comes from; absent from an older judge. */
  recent_over?: number | null
  basis?: 'forecast' | 'recurrence' | null
  origin: string
  /** The warning behind the row, when there is one: the data time of its first forecast alert. */
  episode_id: string | null
  warned_at: string | null
  /** The host's open, real incident. */
  incident_id: string | null
  simulated: boolean
}

export type Outlook = {
  /** The newest forecast origin held, in data time; null when no forecast is held. */
  as_of: string | null
  received_at: string | null
  horizon_h: number | null
  flag_score: number | null
  hosts: number
  /** Hours of history behind the newest forecast; absent or null when not reported. */
  history_h?: number | null
  rows: OutlookRow[]
}

/** "3 h 30 min", "45 min", "2 h". */
export function duration(minutes: number): string {
  const h = Math.floor(minutes / 60)
  const m = minutes % 60
  return [h > 0 ? `${h} h` : '', m > 0 || h === 0 ? `${m} min` : ''].filter(Boolean).join(' ')
}

/** "in 3 h 30 min", measured from the newest reading; null unless the time is still ahead of it. */
export function until(at: string, newestReading: string | null): string | null {
  if (!newestReading) return null
  const minutes = Math.round((Date.parse(at) - Date.parse(newestReading)) / 60_000)
  return minutes > 0 ? `in ${duration(minutes)}` : null
}

/** The When column: "Over the line since 16:00", "Around 16:00 · in 3 h 30 min", "As early as 16:00", or "Within 4 h". `clock` formats a data time. */
export function whenText(row: OutlookRow, newestReading: string | null, horizonH: number, clock: (at: string) => string): string {
  if (row.state === 'breaching' && row.breached_since) return `Over the line since ${clock(row.breached_since)}`
  if (!row.expected_at) return `Within ${horizonH} h`
  const lead = row.expected_basis === 'upper' ? 'As early as' : 'Around'
  const away = until(row.expected_at, newestReading)
  return `${lead} ${clock(row.expected_at)}${away ? ` · ${away}` : ''}`
}

const amount = (value: number, unit: string) => `${Math.round(value * 10) / 10}${unit === '%' ? '%' : ` ${unit}`}`

/** "Average CPU forecast to peak at 100% against a line of 80%." A chance that comes from repeating spikes says so instead. */
export function whySentence(row: OutlookRow, label: string, unit: string): string {
  const line = amount(row.threshold, unit)
  if (row.basis === 'recurrence' && row.recent_over != null) return `${label} over its line of ${line} on ${row.recent_over} of the last 16 readings.`
  return row.peak === null
    ? `${label} forecast to reach its line of ${line}.`
    : `${label} forecast to peak at ${amount(row.peak, unit)} against a line of ${line}.`
}

/** "74%". */
export const chanceText = (chance: number) => `${Math.round(chance * 100)}%`

/** "Warned 1 h 15 min ago", measured from the newest reading; null without a warning or once it is not behind it. */
export function warnedText(row: OutlookRow, newestReading: string | null): string | null {
  if (!row.warned_at || !newestReading) return null
  const minutes = Math.round((Date.parse(newestReading) - Date.parse(row.warned_at)) / 60_000)
  return minutes > 0 ? `Warned ${duration(minutes)} ago` : null
}

/** GET /metrics/lead-time: did the forecast warn of the breaches, over every episode on record. */
export type LeadTime = {
  breaches: number
  predicted: number
  not_predicted: number
  predicted_share: number | null
  median_lead_minutes: number | null
  no_breach: number
  pending: number
}

/** "Predicted 2 of 3 breaches · median warning 2 h 15 min · 1 warning with no breach". Counts, so a small sample is not read as a rate. */
export function leadTimeSentence(summary: LeadTime): string {
  if (summary.breaches === 0) return 'No breaches on record yet'
  return [
    `Predicted ${summary.predicted} of ${summary.breaches} ${summary.breaches === 1 ? 'breach' : 'breaches'}`,
    summary.median_lead_minutes === null ? '' : `median warning ${duration(summary.median_lead_minutes)}`,
    summary.no_breach > 0 ? `${summary.no_breach} ${summary.no_breach === 1 ? 'warning' : 'warnings'} with no breach` : '',
  ]
    .filter(Boolean)
    .join(' · ')
}
