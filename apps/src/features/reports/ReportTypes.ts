// The judge's analytics shapes. Import-free so the CSV builder and its test can load it under node.

type Source = 'detection' | 'prediction' | 'forecasting'

/** Alert time. A share or a median is null when it has nothing to divide: never a made-up 0%. */
export type ResponseTotals = {
  confirmed: number
  unconfirmed: number
  labelled: number
  labelled_real: number
  labelled_false: number
  labelled_share: number | null
  false_alarm_share: number | null
  acknowledged: number
  median_ack_minutes: number | null
  closed_unowned: number
  open_unowned: number
  resolved_manual: number
  resolved_quiet: number
  median_resolve_minutes: number | null
}

export type ResponseGroup = ResponseTotals & { key: string }
export type SourceRow = {
  key: Source
  confirmed: number
  labelled: number
  labelled_false: number
  labelled_real: number
  /** Unlabelled alerts with a breach after them: inferred from the readings, never a label. */
  breach_followed: number
  suggested: number
}

export type ResponseWeek = ResponseTotals & { from_date: string; to_date: string; by_source: SourceRow[] }

export type ResponseReport = {
  clock: 'alert'
  from_date: string
  to_date: string
  site: string | null
  host: string | null
  totals: ResponseTotals
  previous: ResponseTotals
  by_source: SourceRow[]
  by_site: ResponseGroup[]
  by_host: ResponseGroup[]
  /** Seven-day blocks, oldest first; the newest ends at `to_date`. */
  weeks: ResponseWeek[]
}

/** One confirmed incident, as the register lists it. */
export type IncidentRow = {
  id: string
  host: string
  site: string
  status: 'open' | 'resolved'
  confirmed_at: string
  observed_at: string | null
  sources: Source[]
  owner: string | null
  ack_minutes: number | null
  label: 'real_incident' | 'false_alarm' | null
  resolution: 'quiet' | 'manual' | null
  resolve_minutes: number | null
}

/** Data time: breach episodes. A share or a median is null when it has nothing to divide. */
export type PredictionTotals = {
  breaches: number
  /** Breaches warned of beforehand by forecasting or prediction, each counted once. */
  predicted: number
  /** Of those, the ones forecasting warned of: forecast warnings are the ones that can end with no breach. Absent from an older judge. */
  forecast_warned?: number
  not_predicted: number
  predicted_share: number | null
  median_lead_minutes: number | null
  lead_60_plus: number
  lead_minutes_total: number
  no_breach: number
  no_breach_share: number | null
  pending: number
}

export type PredictionGroup = PredictionTotals & { key: string }

export type WarnedBy = { key: 'forecasting' | 'prediction'; breaches_warned: number; median_lead_minutes: number | null }

/** Forecasting's own warnings that a breach followed: the judge's count, or (from an older judge) all warned breaches. */
export const forecastWarned = (t: { predicted: number; forecast_warned?: number }) => t.forecast_warned ?? t.predicted
export type PredictionWeek = PredictionTotals & { from_date: string; to_date: string }

export type PredictionReport = {
  clock: 'data'
  from_date: string
  to_date: string
  site: string | null
  host: string | null
  metric: string | null
  totals: PredictionTotals
  previous: PredictionTotals
  lead_histogram: { bin: '<1h' | '1-2h' | '2-3h' | '3-4h' | '4h+'; count: number }[]
  /** By the chance when the warning was first raised; warnings start at 50%, so there is no lower band. */
  calibration: { bin: '50-69' | '70-89' | '90-100'; warnings: number; breached: number }[]
  by_metric: PredictionGroup[]
  by_site: PredictionGroup[]
  by_host: PredictionGroup[]
  /** Seven-day blocks, oldest first; the newest ends at `to_date`. */
  weeks: PredictionWeek[]
  /** The fixed-line comparison, in host-days: one host on one UTC day. */
  baseline: Baseline
  /** Of the breaches, how many each model had a real verdict for within an hour; null until verdicts carry a reading time. */
  flagged_by: { key: 'detection' | 'prediction'; breaches_flagged: number }[] | null
  /** Each warning model's own count of breaches warned of, and its median lead. Absent from an older judge. */
  warned_by?: WarnedBy[]
}

export type Baseline = {
  /** Distinct (host, day) of the recorded breaches: what a fixed-line monitor would have alerted on. */
  breach_host_days: number
  /** Distinct (host, day) of Sentinel's real confirmed alerts; null until a model service sends `observed_at`. */
  alert_host_days: number | null
}

export type Outcome = 'pending' | 'predicted' | 'not_predicted' | 'no_breach'

/** One breach episode, as the register lists it. Times are data time. */
export type EpisodeRow = {
  id: string
  host: string
  metric: string
  outcome: Outcome
  predicted_at: string | null
  predicted_chance: number | null
  breach_at: string | null
  lead_minutes: number | null
  horizon_h: number
  threshold: number | null
  last_flagged_at: string | null
}

/** The forecast of the batch that raised a warning, as the judge kept it (the shape the metrics chart draws). */
export type WarningForecast = {
  metric: string
  threshold: number | null
  breach: Record<'1h' | '4h' | '12h', number> | null
  forecast: { time: string; p10: number; p50: number; p90: number }[]
}

/** GET /episodes/{id}: the row plus the forecast its warning was raised on; null with no warning, or before it was kept. */
export type EpisodeDetail = EpisodeRow & { warning_forecast: WarningForecast | null }
