// The model scorecard on the Report and Model health: each alerting model on one row, with the same columns for all,
// and a plain conclusion. Import-light so node --test can load it. Any input may be null (its service failed): that
// model's cells alone say "unavailable".
import { duration } from '../dashboard/Outlook.ts'
import { ratingHeadline } from '../models/TrackRecord.ts'
import { MIN_SAMPLE } from './Headline.ts'
import type { WarnedBy } from './ReportTypes.ts'

type Counts = { buckets: number; tp: number; fp: number; fn: number; tn: number; recall: number | null; fpr: number | null }

/** One model's alerts in alert time, as the judge's `by_source` gives them. Only a person's click makes a label. */
export type SourceFigures = {
  key: 'detection' | 'prediction' | 'forecasting'
  confirmed: number
  labelled: number
  labelled_false: number
  labelled_real: number
  /** Unlabelled alerts with a breach after them: inferred from the readings, never counted as labelled. */
  breach_followed: number
  suggested: number
}

export type LabelCounts = { real: number; real_flagged: number; false_alarm: number; false_flagged: number }

export type ModelInputs = {
  /** Data time: the prediction report's totals for the period. */
  forecasting: { breaches: number; predicted: number; median_lead_minutes: number | null } | null
  /** Data time: the prediction report's `flagged_by`; null while no verdict carries a data time. */
  flagged: { key: 'detection' | 'prediction'; breaches_flagged: number }[] | null
  /** Alert time: the response report's `by_source`; null when the judge could not be read. */
  alerts: SourceFigures[] | null
  /** Monitoring's GET /performance. */
  prediction: { as_of: string | null; windows: { '7d': Counts } | null; targets: { max_fpr: number } } | null
  /** Monitoring's GET /performance/labelled; absent or null when the judge could not be read (the line is then left out). */
  labelCheck?: LabelCounts | null
  /** Data time: the prediction report's `warned_by`, each warning model's own breaches warned of; absent from an older judge. */
  warnedBy?: WarnedBy[] | null
  /** The RCA service's GET /ratings/summary. */
  rootCause: { total: number; rated: number; right: number; accuracy: number | null } | null
}

export type Fraction = { part: number; whole: number }

/** One alerting model on the scorecard: the same columns for every model, so the rows can be compared. */
export type ScorecardRow = {
  key: SourceFigures['key']
  model: string
  /** What the model does, in a few words. */
  role: string
  /** Confirmed alerts in the period; null when the judge could not be read. */
  alerts: number | null
  labelled: number | null
  real: Fraction | null
  falseAlarms: Fraction | null
  /** Breaches the model caught; null when the breach figures or its verdict times are unavailable. */
  caught: Fraction | null
  /** How "caught" is counted for this model, or why it is not known. */
  caughtNote: string | null
  /** The plain conclusion, and the tone of its status marker. */
  reading: string
  tone: 'positive' | 'warning' | 'neutral'
  /** A route, or `#id` for a section of the Report. */
  link: string
}

/** The one-line conclusion for a model's alerts: never a verdict from fewer than MIN_SAMPLE labels. */
export function reading(f: SourceFigures | undefined): { reading: string; tone: ScorecardRow['tone'] } {
  if (!f) return { reading: 'Figures unavailable', tone: 'neutral' }
  if (f.confirmed === 0) return { reading: 'No alerts in this period', tone: 'neutral' }
  if (f.labelled < MIN_SAMPLE) return { reading: `Too few labels to judge (${f.labelled} of ${MIN_SAMPLE} needed)`, tone: 'neutral' }
  if (f.labelled_false * 2 > f.labelled) return { reading: 'Noisy: most labelled alerts were false alarms', tone: 'warning' }
  if (f.labelled_false * 2 === f.labelled) return { reading: 'Half its labelled alerts were false alarms', tone: 'warning' }
  return { reading: 'Mostly real alerts', tone: 'positive' }
}

function alertColumns(f: SourceFigures | undefined) {
  return {
    alerts: f ? f.confirmed : null,
    labelled: f ? f.labelled : null,
    real: f ? { part: f.labelled_real, whole: f.labelled } : null,
    falseAlarms: f ? { part: f.labelled_false, whole: f.labelled } : null,
    ...reading(f),
  }
}

/** Breaches a detecting model flagged within an hour: unknown until its verdicts carry a reading time. */
function flaggedColumns(key: 'detection' | 'prediction', breaches: number | null, flagged: ModelInputs['flagged']) {
  if (breaches === null) return { caught: null, caughtNote: 'Breach figures unavailable' }
  const row = flagged?.find((f) => f.key === key)
  if (!row) return { caught: null, caughtNote: 'Not known yet' }
  return { caught: { part: row.breaches_flagged, whole: breaches }, caughtNote: 'Flagged within an hour either side' }
}

/** Breaches a warning model warned of beforehand, and its median lead. */
function warnedColumns(warned: WarnedBy, breaches: number) {
  const lead = warned.median_lead_minutes
  return { caught: { part: warned.breaches_warned, whole: breaches }, caughtNote: lead ? `Warned a median ${duration(lead)} ahead` : 'Warned before the breach' }
}

/** The scorecard's three alerting models, on the Report and on Model health from this one function. */
export function scorecardRows({ forecasting, flagged, alerts, warnedBy }: ModelInputs): ScorecardRow[] {
  const by = (key: SourceFigures['key']) => alerts?.find((row) => row.key === key)
  const breaches = forecasting ? forecasting.breaches : null
  const lead = forecasting?.median_lead_minutes ?? null
  const warned = (key: WarnedBy['key']) => (breaches === null ? undefined : warnedBy?.find((row) => row.key === key))
  return [
    {
      key: 'forecasting',
      model: 'Forecasting',
      role: 'Warns before a metric crosses its limit',
      ...alertColumns(by('forecasting')),
      // The judge's own split when it has one: the totals also count breaches only prediction warned of.
      ...(warned('forecasting') ? warnedColumns(warned('forecasting')!, breaches!) : {
        caught: forecasting ? { part: forecasting.predicted, whole: forecasting.breaches } : null,
        caughtNote: forecasting ? (lead === null ? 'Warned before the breach' : `Warned a median ${duration(lead)} ahead`) : 'Breach figures unavailable',
      }),
      link: '#report-prediction',
    },
    {
      key: 'detection',
      model: 'Detection',
      role: 'Flags behaviour that is unusual for the host',
      ...alertColumns(by('detection')),
      ...flaggedColumns('detection', breaches, flagged),
      link: '/judge?source=detection',
    },
    {
      key: 'prediction',
      model: 'Prediction',
      role: 'Warns when a host is heading into a critical state',
      ...alertColumns(by('prediction')),
      ...(warned('prediction') ? warnedColumns(warned('prediction')!, breaches!) : flaggedColumns('prediction', breaches, flagged)),
      link: '/models#prediction-detail',
    },
  ]
}

/** Root cause raises no alerts, so it is one line under the scorecard rather than a row. */
export function rootCauseLine(rootCause: ModelInputs['rootCause']): string {
  return rootCause ? `Root-cause suggestions: ${ratingHeadline(rootCause.rated, rootCause.total, rootCause.accuracy)}` : 'Root-cause ratings unavailable'
}

/** Spec S6: the serving model against the incidents operators labelled, as counts. Never infers a false alarm. */
export function labelCheckLine({ real, real_flagged, false_alarm, false_flagged }: LabelCounts): string {
  if (real + false_alarm === 0) return 'No labelled incidents to check against'
  return [
    real > 0 ? `Flagged ${real_flagged} of ${real} incidents operators called real` : null,
    false_alarm > 0 ? `${real > 0 ? 'still flags' : 'Flags'} ${false_flagged} of ${false_alarm} they called false alarms` : null,
  ]
    .filter(Boolean)
    .join(' · ')
}

/** The note under the scorecard: how to read its columns, in two sentences. */
export const SCORECARD_NOTE =
  'Real and false alarms count only the alerts someone labelled, and an alert two models flagged counts under each. A breach is caught by forecasting when it alerted for it, and by prediction when it flagged the host in the 4 h before it; detection counts a flag within an hour either side of it.'

export type TrendWeek = { to_date: string; confirmed: number; real: number; followed: number }

/** One model's weeks as counts: confirmed alerts, how many were labelled real, how many a breach followed. Null from an older judge. */
export function trend(weeks: { to_date: string; by_source?: SourceFigures[] }[], key: SourceFigures['key']): TrendWeek[] | null {
  const rows = weeks.map((week) => ({ week, row: week.by_source?.find((r) => r.key === key) }))
  if (rows.some(({ row }) => !row)) return null
  return rows.map(({ week, row }) => ({ to_date: week.to_date, confirmed: row!.confirmed, real: row!.labelled_real, followed: row!.breach_followed }))
}

/** How many different hosts the risk outlook has rows for, leaving out simulated ones. */
export function hostsAtRisk(rows: { host: string; simulated: boolean }[]): number {
  return new Set(rows.filter((row) => !row.simulated).map((row) => row.host)).size
}

/** "3 hosts likely to breach in the next 4 h"; null when there are none (the "Right now" line then leaves it out). */
export function outlookClause(rows: { host: string; simulated: boolean }[], horizonH: number | null): string | null {
  const hosts = hostsAtRisk(rows)
  if (hosts === 0) return null
  return `${hosts} ${hosts === 1 ? 'host' : 'hosts'} likely to breach in the next ${horizonH ?? 4} h`
}
