import { ApiError, apiGet } from '../../shared/lib/Api'
import type { MetricKey } from './data/MetricDefinitions'

export type Host = { host: string; site: string; last_seen: string }

export type MetricsDataPoint = { _time: string } & Partial<Record<MetricKey, number>>

export type HostMetrics = {
  host: string
  site: string
  metrics: MetricKey[]
  points: MetricsDataPoint[]
  /** The host's oldest reading still kept; absent from an older data service or when it has none. */
  retained_since?: string | null
}

export type LatestReading = {
  host: string
  site: string
  time: string
  // Only the metrics the feed carried for that bucket: real exports have gaps.
  values: Partial<Record<MetricKey, number>>
}

// Host and metric data is read through the gateway, same origin as /auth.
// Override VITE_DATA_API_URL to hit a data service directly (e.g. :8003).
const DATA_API = import.meta.env.VITE_DATA_API_URL ?? '/api/data'

export function fetchHosts() {
  return apiGet<Host[]>(`${DATA_API}/hosts`, 'Could not load hosts')
}

export function fetchLatest() {
  return apiGet<LatestReading[]>(`${DATA_API}/metrics/latest`, 'Could not load the latest readings')
}

/** A host the data service has no readings for (flagged before its metrics arrived) has an empty series, not an error. */
export async function fetchHostMetrics(host: string, range?: { since: string; until: string }): Promise<HostMetrics> {
  const query = range ? `?since=${encodeURIComponent(range.since)}&until=${encodeURIComponent(range.until)}` : ''
  try {
    return await apiGet<HostMetrics>(`${DATA_API}/hosts/${encodeURIComponent(host)}/metrics${query}`, 'Could not load metrics')
  } catch (cause) {
    if (cause instanceof ApiError && cause.status === 404) return { host, site: '', metrics: [], points: [] }
    throw cause
  }
}
