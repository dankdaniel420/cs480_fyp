// Pure helpers for the predicted-breach-scenario panel; no imports so node's test runner loads it directly.

export type BreachScenario = {
  id: string
  host: string
  metric: string
  onset: string
  threshold: number
  lead_h: number
  start_at: string
  phase: 'ahead' | 'run-up' | 'breached'
}

export type ScenarioList = { replay_time: string | null; active: BreachScenario | null; upcoming: BreachScenario[] }

const HOUR_MS = 3_600_000
const METRIC_LABELS: Record<string, string> = { Avg_CPU: 'CPU', LoadAvg: 'Load average' }

const FULL_HISTORY_H = 672 // 28 days: what the forecast is evaluated on

/** "Forecast warming up: 37 h of 28 days", while the history behind a forecast is short; null when full or unknown. */
export function warmingUp(historyH: number | null | undefined): string | null {
  if (historyH == null || historyH >= FULL_HISTORY_H) return null
  return `Forecast warming up: ${Math.round(historyH)} h of 28 days`
}

/** The outlook's one-line caveat while forecasting has under 28 days of history; null when full or unknown. */
export function warmingNote(historyH: number | null | undefined): string | null {
  if (historyH == null || historyH >= FULL_HISTORY_H) return null
  return `Forecasts are warming up: ${Math.round(historyH)} h of 28 days of history, so early warnings may be missed.`
}

type ScenarioForecast = { horizon_h: number; metrics: { metric: string; breach: Record<string, number> | null }[] }

/** The chance of a breach within the forecast's horizon for the scenario's own metric, not the host's highest across metrics; null when it has none. */
export function scenarioChance(forecast: ScenarioForecast, metric: string): number | null {
  return forecast.metrics.find((m) => m.metric === metric)?.breach?.[`${forecast.horizon_h}h`] ?? null
}

export const metricLabel = (metric: string) => METRIC_LABELS[metric] ?? metric

/** "breach in 2h 15m of replay time", or "breach reached" once the replay is at or past the onset. */
export function countdown(onset: string, replayTime: string | null): string {
  if (!replayTime) return 'replay time unknown'
  const minutes = Math.floor((Date.parse(onset) - Date.parse(replayTime)) / 60_000)
  if (!(minutes > 0)) return 'breach reached'
  return `breach in ${Math.floor(minutes / 60)}h ${minutes % 60}m of replay time`
}

/** The verdicts for `host` about readings at or after `startAt`: both are data time, so a reload or a wall-clock gap cannot move them. */
export function alertsFrom<V extends { host: string; observed_at?: string | null }>(verdicts: V[], host: string, startAt: string): V[] {
  const from = Date.parse(startAt)
  return verdicts.filter((item) => item.host === host && item.observed_at && Date.parse(item.observed_at) >= from)
}

/** The episode, only if its warning (or, with none, its breach) began at or after `startAt`: an earlier one belongs to an earlier run. */
export function episodeFrom<E extends { predicted_at: string | null; breach_at: string | null }>(episode: E | null | undefined, startAt: string): E | null {
  const began = episode?.predicted_at ?? episode?.breach_at
  return episode && began && Date.parse(began) >= Date.parse(startAt) ? episode : null
}

export type Outcome = 'pending' | 'predicted' | 'not_predicted' | 'no_breach'

/**
 * Pace the replay while a scenario is active (also 'ahead', so a failed first advance is retried), until its episode
 * has an outcome or the replay is an hour past the breach.
 */
export function shouldAdvance(scenario: BreachScenario | null, replayTime: string | null, outcome: Outcome | null = null): boolean {
  if (!scenario || (outcome !== null && outcome !== 'pending')) return false
  if (!replayTime) return true
  return Date.parse(replayTime) < Date.parse(scenario.onset) + HOUR_MS
}
