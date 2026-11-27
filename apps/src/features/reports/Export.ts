// The report's CSV files, built from what the page loaded. Import-light so node --test can load it.
// Shares go out as their numerator and denominator, never a rounded percentage: the reader applies their own rule.
import { type CsvCell, toCsv } from '../../shared/lib/Csv.ts'
import type { ModelInputs } from './Models.ts'
import { siteOf } from './Period.ts'
import { type EpisodeRow, forecastWarned, type IncidentRow, type PredictionReport, type PredictionTotals, type ResponseReport, type ResponseTotals } from './ReportTypes.ts'

export type CsvFile = { name: string; content: string }

const utc = (day: string | null) => (day === null ? null : `${day}T00:00:00Z`)

/** [measure, value, numerator, denominator]: a ratio has no value of its own. */
type Measure = [string, CsvCell, CsvCell, CsvCell]

function responseMeasures(t: ResponseTotals): Measure[] {
  return [
    ['confirmed_alerts', t.confirmed, null, null],
    ['unconfirmed_flags', t.unconfirmed, null, null],
    ['labelled_alerts', null, t.labelled, t.confirmed],
    ['false_alarms_of_labelled', null, t.labelled_false, t.labelled],
    ['acknowledged', null, t.acknowledged, t.confirmed],
    ['median_ack_minutes', t.median_ack_minutes, null, null],
    ['closed_with_no_owner', t.closed_unowned, null, null],
    ['open_with_no_owner', t.open_unowned, null, null],
    ['resolved_by_a_person', t.resolved_manual, null, null],
    ['went_quiet', t.resolved_quiet, null, null],
    ['median_resolve_minutes', t.median_resolve_minutes, null, null],
  ]
}

function predictionMeasures(t: PredictionTotals): Measure[] {
  return [
    ['breaches', t.breaches, null, null],
    ['breaches_warned_of', null, t.predicted, t.breaches],
    ['median_lead_minutes', t.median_lead_minutes, null, null],
    ['warned_of_with_60_min_or_more', null, t.lead_60_plus, t.predicted],
    ['lead_minutes_total', t.lead_minutes_total, null, null],
    ['warnings_with_no_breach', null, t.no_breach, forecastWarned(t) + t.no_breach],
    ['warnings_still_open', t.pending, null, null],
  ]
}

type Source = { clock: 'data' | 'alert'; from: string | null; to: string | null; now: Measure[]; before: Measure[] }

/** One row per measure, this period and the previous one (a ratio's previous is "numerator/denominator"). Each clock keeps its own dates. */
function summary(sources: Source[]): string {
  return toCsv(
    ['measure', 'clock', 'from_utc', 'to_utc', 'value', 'previous_value', 'numerator', 'denominator'],
    sources.flatMap(({ clock, from, to, now, before }) =>
      now.map(([measure, value, numerator, denominator], index) => {
        const [, previous, previousNumerator, previousDenominator] = before[index]
        return [measure, clock, utc(from), utc(to), value, numerator === null ? previous : previousNumerator === null ? null : `${previousNumerator}/${previousDenominator}`, numerator, denominator]
      }),
    ),
  )
}

/** The model table's figures as measures. They have no previous period. Ratings are all-time, so they carry no dates. */
function modelSources(models: ModelInputs, report: ResponseReport): Source[] {
  const blank = (now: Measure[]) => now.map(([measure]): Measure => [measure, null, null, null])
  const sources: Source[] = []
  const add = (clock: Source['clock'], from: string | null, to: string | null, now: Measure[]) => sources.push({ clock, from, to, now, before: blank(now) })
  const { prediction, rootCause } = models
  const detection = models.alerts?.find((row) => row.key === 'detection')
  if (detection) add('alert', report.from_date, report.to_date, [['detection_labelled_real', null, detection.labelled - detection.labelled_false, detection.labelled]])
  const week = prediction?.windows?.['7d']
  if (prediction?.as_of && week) {
    const to = prediction.as_of.slice(0, 10)
    const from = new Date(Date.parse(to) - 7 * 86_400_000).toISOString().slice(0, 10)
    add('data', from, to, [
      ['prediction_recall_vs_rule_labels', null, week.tp, week.tp + week.fn],
      ['prediction_false_positives_vs_rule_labels', null, week.fp, week.fp + week.tn],
    ])
  }
  if (rootCause) add('alert', null, null, [['rca_rated_right', null, rootCause.right, rootCause.rated]])
  return sources
}

const none = (n: number): CsvCell[] => Array<CsvCell>(n).fill(null)

/** One row per week, a column group per clock; a week with nothing at all has empty figures, not zeros. */
function weekly(report: ResponseReport, prediction: PredictionReport | null): string {
  const data = (week: number): CsvCell[] => {
    const w = prediction?.weeks[week]
    if (!w) return none(5)
    const empty = w.breaches + w.no_breach + w.pending === 0
    return [utc(w.from_date), utc(w.to_date), ...(empty ? none(3) : [w.breaches, w.predicted, w.median_lead_minutes])]
  }
  return toCsv(
    [
      ...(prediction ? ['data_week_from_utc', 'data_week_to_utc', 'breaches', 'warned_of', 'median_lead_minutes'] : []),
      'alert_week_from_utc',
      'alert_week_to_utc',
      'confirmed_alerts',
      'labelled_alerts',
      'false_alarms',
      'median_ack_minutes',
    ],
    report.weeks.map((week, index) => {
      const empty = week.confirmed + week.unconfirmed === 0
      return [
        ...(prediction ? data(index) : []),
        utc(week.from_date),
        utc(week.to_date),
        ...(empty ? none(4) : [week.confirmed, week.labelled, week.labelled_false, week.median_ack_minutes]),
      ]
    }),
  )
}

/** One row per episode of the period, in data time. */
function episodes(rows: EpisodeRow[]): string {
  return toCsv(
    ['host', 'site', 'metric', 'outcome', 'predicted_at_utc', 'predicted_chance', 'breach_at_utc', 'lead_minutes', 'clock'],
    rows.map((row) => [row.host, siteOf(row.host), row.metric, row.outcome, row.predicted_at, row.predicted_chance, row.breach_at, row.lead_minutes, 'data']),
  )
}

/** One row per confirmed incident of the period. Owner names are on screen for every role already. */
function incidents(rows: IncidentRow[]): string {
  return toCsv(
    ['incident_id', 'host', 'site', 'confirmed_at_utc', 'observed_at_utc', 'sources', 'owner', 'ack_minutes', 'label', 'status', 'resolution', 'resolve_minutes', 'clock'],
    rows.map((row) => [
      row.id,
      row.host,
      row.site,
      row.confirmed_at,
      row.observed_at,
      row.sources.join(';'),
      row.owner,
      row.ack_minutes,
      row.label,
      row.status,
      row.resolution,
      row.resolve_minutes,
      'alert',
    ]),
  )
}

export type ReportCsvInput = {
  report: ResponseReport
  rows: IncidentRow[]
  /** Null when the judge has no prediction figures: the files then hold the alert side alone. */
  prediction: PredictionReport | null
  episodes: EpisodeRow[] | null
  /** The model table's inputs, for the summary file; null when the table is not on the page. */
  models?: ModelInputs | null
}

/** The files, named `sentinel-<what>-<last day of the period>-<7d|28d>.csv`; the episodes file only with prediction figures. */
export function reportCsvFiles(input: ReportCsvInput, last: string, days: number): CsvFile[] {
  const { report, rows, prediction } = input
  const name = (what: string) => `sentinel-${what}-${last}-${days}d.csv`
  const sources: Source[] = [
    ...(prediction
      ? [{ clock: 'data' as const, from: prediction.from_date, to: prediction.to_date, now: predictionMeasures(prediction.totals), before: predictionMeasures(prediction.previous) }]
      : []),
    { clock: 'alert', from: report.from_date, to: report.to_date, now: responseMeasures(report.totals), before: responseMeasures(report.previous) },
    ...(input.models ? modelSources(input.models, report) : []),
  ]
  return [
    { name: name('summary'), content: summary(sources) },
    { name: name('weekly'), content: weekly(report, prediction) },
    ...(prediction && input.episodes ? [{ name: name('episodes'), content: episodes(input.episodes) }] : []),
    { name: name('incidents'), content: incidents(rows) },
  ]
}
