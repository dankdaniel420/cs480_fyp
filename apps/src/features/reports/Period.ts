// The report's period and its two clocks, kept in the URL. Import-light so node --test can load it.
import { formatRange, parseIso } from '../../shared/lib/Calendar.ts'
import { REPLAY_AFTER_MS } from '../shell/ReplayClock.ts'

export type Period = {
  days: 7 | 28
  /** Inclusive last day of the data-time period; null means the newest reading's day. */
  dataTo: string | null
  /** Inclusive last day of the alert-time period; null means today (UTC). */
  alertTo: string | null
  site: string | null
}

/** A window of UTC days: `to` is exclusive, as the judge's API takes it; `last` is the inclusive last day. */
export type Window = { from: string; to: string; last: string }

export type ResolvedPeriod = {
  days: 7 | 28
  site: string | null
  /** The newest reading is over a day old: readings and alerts run on different clocks. */
  replay: boolean
  data: Window
  alert: Window
}

const ISO_DAY = /^\d{4}-\d{2}-\d{2}$/

const day = (value: string | null) => (value !== null && ISO_DAY.test(value) && !Number.isNaN(Date.parse(value)) ? value : null)

export function addDays(iso: string, days: number): string {
  const [y, m, d] = iso.split('-').map(Number)
  return new Date(Date.UTC(y, m - 1, d + days)).toISOString().slice(0, 10)
}

/** Anything but 28 days is 7; a bad date is the default end. */
export function periodFromUrl(params: URLSearchParams): Period {
  return {
    days: params.get('days') === '28' ? 28 : 7,
    dataTo: day(params.get('data_to')),
    alertTo: day(params.get('alert_to')),
    site: params.get('site') || null,
  }
}

export function periodToUrl(period: Period): string {
  const params = new URLSearchParams({ days: String(period.days) })
  if (period.dataTo) params.set('data_to', period.dataTo)
  if (period.alertTo) params.set('alert_to', period.alertTo)
  if (period.site) params.set('site', period.site)
  return params.toString()
}

/** The `days` ending on the inclusive day `last`: rangeOf('2026-05-30', 7) is 24–31 May, the 31st excluded. */
export function rangeOf(last: string, days: number): Window {
  return { from: addDays(last, 1 - days), to: addDays(last, 1), last }
}

/** One clock when the newest reading is within a day of now (or unknown); two in a replay. */
export function sameClock(newestReading: string | null, now: Date): boolean {
  return newestReading === null || now.getTime() - Date.parse(newestReading) <= REPLAY_AFTER_MS
}

export function resolvePeriod(period: Period, newestReading: string | null, now: Date): ResolvedPeriod {
  const today = now.toISOString().slice(0, 10)
  const replay = !sameClock(newestReading, now)
  const alertLast = period.alertTo ?? today
  const dataLast = replay ? (period.dataTo ?? newestReading?.slice(0, 10) ?? today) : alertLast
  return { days: period.days, site: period.site, replay, data: rangeOf(dataLast, period.days), alert: rangeOf(alertLast, period.days) }
}

/** "24 – 30 May 2026" */
export function rangeLabel(window: Window): string {
  return formatRange(parseIso(window.from), parseIso(window.last))
}

/** "Data time · 24 – 30 May 2026" in a replay; null when one clock covers the page and the header says the dates. */
export function clockLabel(resolved: ResolvedPeriod, clock: 'data' | 'alert'): string | null {
  if (!resolved.replay) return null
  return `${clock === 'data' ? 'Data time' : 'Alert time'} · ${rangeLabel(resolved[clock])}`
}

/** The site is the second label of a host name, as the data service says (`4595.ldn.domain.net` is `ldn`). */
export function siteOf(host: string): string {
  return host.split('.')[1] || 'unknown'
}
