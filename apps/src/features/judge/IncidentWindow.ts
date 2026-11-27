// Which readings an incident page shows. Flags carry the data time of the bucket a model scored
// (observed_at); the alert times run on the wall clock, months ahead of the replayed data.

const HOUR_MS = 3_600_000
const BEFORE_MS = 12 * HOUR_MS
const AFTER_MS = 4 * HOUR_MS

export type MetricsView = 'incident' | 'now'

export type IncidentWindow = {
  since: string
  until: string
  /** `until`, cut at the newest reading: where the charts actually end. */
  shownUntil: string
  /** Readings can still arrive inside it, so it is worth polling. */
  open: boolean
}

/**
 * 12 h before the first flagged bucket to 4 h after the last. `newest` is the host's newest reading;
 * until it is known the window is uncut and counts as closed, the usual case for a past incident.
 */
export function incidentWindow(first: string, last: string, newest: string | undefined): IncidentWindow {
  const until = Date.parse(last) + AFTER_MS
  const newestAt = newest === undefined ? Infinity : Date.parse(newest)
  return {
    since: new Date(Date.parse(first) - BEFORE_MS).toISOString(),
    until: new Date(until).toISOString(),
    shownUntil: new Date(Math.min(until, newestAt)).toISOString(),
    open: until > newestAt,
  }
}

/** The data service keeps this many days of readings (DATA_WINDOW_HOURS). */
export const RETENTION_DAYS = 7

/** The message for an empty window that ended before the oldest retained reading, else null (the host was just quiet). */
export function tooOldMessage(until: string, retainedSince: string | null | undefined): string | null {
  if (!retainedSince || Date.parse(until) >= Date.parse(retainedSince)) return null
  return `Readings from this time are no longer kept. The data service keeps the last ${RETENTION_DAYS} days.`
}

/** What the person picked, else the incident's own time when its flags have one. */
/** What the corner figure on each chart is called: a closed past window ends at its last reading, not at "latest". */
export function latestLabel(past: { open: boolean } | null): string {
  return past && !past.open ? 'At window end' : 'Latest'
}

export function metricsView(chosen: MetricsView | null, hasDataTimes: boolean): MetricsView {
  if (!hasDataTimes) return 'now'
  return chosen ?? 'incident'
}
