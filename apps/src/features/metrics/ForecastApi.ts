import { apiGet } from '../../shared/lib/Api'
import type { Outlook } from '../dashboard/Outlook'
import type { MetricKey } from './data/MetricDefinitions'

export type ForecastStep = { time: string; p10: number; p50: number; p90: number }

export type BreachHorizon = '1h' | '4h' | '12h'

export type MetricForecast = {
  metric: MetricKey
  // The breach line, where the pipeline defines one for this metric (CPU, load,
  // queue, wait, swap); null for the rest, which are forecast without one.
  threshold: number | null
  // How many 15-minute steps in a row over the line make a breach; absent from an older forecasting service.
  sustain?: number | null
  // Chance of a sustained breach within each horizon; null without a breach line.
  breach: Record<BreachHorizon, number> | null
  // How many of the last 16 readings are at or over the line, and where the chance comes from; absent from an older
  // forecasting service, and null without a line.
  recent_over?: number | null
  basis?: 'forecast' | 'recurrence' | null
  // The next 12 hours, one 15-minute step each: the forecast's 10th, 50th and 90th percentiles.
  forecast: ForecastStep[]
}

// One host's forecast from one batch, as the judge serves it.
export type ForecastRecord = {
  id: string
  host: string
  source_id: string
  origin: string
  horizon_h: number
  flag_score: number
  // Hours of history behind the forecast (672 is the full 28 days); absent from an older forecasting service.
  history_h?: number | null
  will_breach: boolean
  breach_score: number | null
  breaching_metrics: MetricKey[]
  metrics: MetricForecast[]
  created_at: string
}

// Forecasts come from the judge, which holds each host's newest one from the
// forecasting service, through the gateway like the verdicts. Override
// VITE_JUDGE_API_URL to hit a judge service directly (e.g. http://localhost:8002).
const JUDGE_API = import.meta.env.VITE_JUDGE_API_URL ?? '/api/judge'

/** What the held forecasts say is likely to breach within their horizon, soonest first. */
export function fetchOutlook() {
  return apiGet<Outlook>(`${JUDGE_API}/outlook`, 'Could not load the risk outlook')
}

/** The host's newest forecast, or null before the first one. */
export async function fetchLatestForecast(host: string) {
  const records = await apiGet<ForecastRecord[]>(
    `${JUDGE_API}/forecasts?host=${encodeURIComponent(host)}&limit=1`,
    'Could not load the forecast',
  )
  return records[0] ?? null
}
