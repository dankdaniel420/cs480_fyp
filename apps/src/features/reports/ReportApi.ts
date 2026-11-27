import { ApiError, apiGet } from '../../shared/lib/Api'
import type { EpisodeDetail, EpisodeRow, IncidentRow, PredictionReport, ResponseReport } from './ReportTypes'

export type * from './ReportTypes'

// Read through the gateway like every judge call. Override VITE_JUDGE_API_URL to hit a judge directly.
const JUDGE_API = import.meta.env.VITE_JUDGE_API_URL ?? '/api/judge'

/** `to` is exclusive, as the judge takes it. */
type Query = { from: string; to: string; site: string | null }

const params = (query: Query, extra: Record<string, string> = {}) =>
  new URLSearchParams({ from: query.from, to: query.to, ...(query.site ? { site: query.site } : {}), ...extra })

export function fetchResponseReport(query: Query, weeks = 8) {
  return apiGet<ResponseReport>(`${JUDGE_API}/analytics/response?${params(query, { weeks: String(weeks) })}`, 'Could not load the report')
}

/** The newest `limit` confirmed incidents of the period; the totals come from the report, not from counting these. */
export function fetchIncidentRows(query: Query, limit = 500) {
  return apiGet<IncidentRow[]>(`${JUDGE_API}/analytics/incidents?${params(query, { limit: String(limit) })}`, 'Could not load the incident register')
}

/**
 * The prediction figures, in data time. `report` is null when the judge has no such route yet (a 404): the page
 * then leaves the prediction sections out rather than showing an error.
 */
export async function fetchPrediction(query: Query, weeks = 8): Promise<{ report: PredictionReport | null }> {
  try {
    return { report: await apiGet<PredictionReport>(`${JUDGE_API}/analytics/prediction?${params(query, { weeks: String(weeks) })}`, 'Could not load the prediction figures') }
  } catch (cause) {
    if (cause instanceof ApiError && cause.status === 404) return { report: null }
    throw cause
  }
}

/** The newest `limit` episodes of the period, by breach or by warning when none followed: the rows behind the prediction totals. */
export function fetchEpisodes(query: Query, limit = 500) {
  return apiGet<EpisodeRow[]>(`${JUDGE_API}/episodes?${params(query, { limit: String(limit) })}`, 'Could not load the episode register')
}

/** One episode with the forecast its warning was raised on: fetched when its register row is opened. */
export function fetchEpisode(id: string) {
  return apiGet<EpisodeDetail>(`${JUDGE_API}/episodes/${encodeURIComponent(id)}`, 'Could not load the episode')
}
