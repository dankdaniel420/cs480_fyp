/**
 * Every timestamp on screen goes through here. The wire format is always UTC
 * ISO-8601; the user's timezone is applied only when rendering, and the zone
 * is always shown, so two operators in different cities read the same alert
 * the same way. Pure on purpose (no React), so it can be tested on its own.
 */

export type TimeStyle = 'datetime' | 'time' | 'date'

const STYLES: Record<TimeStyle, Intl.DateTimeFormatOptions> = {
  datetime: { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23', timeZoneName: 'short' },
  time: { hour: '2-digit', minute: '2-digit', hourCycle: 'h23', timeZoneName: 'short' },
  date: { day: 'numeric', month: 'short', year: 'numeric' },
}

const cache = new Map<string, Intl.DateTimeFormat>()

/** "29 Mar 2026, 08:30 GMT+8". Locale is en-GB throughout (spec non-goal: other locales). */
export function formatTime(when: string | Date, style: TimeStyle, timeZone: string): string {
  const key = `${style}|${timeZone}`
  let formatter = cache.get(key)
  if (!formatter) {
    formatter = new Intl.DateTimeFormat('en-GB', { ...STYLES[style], timeZone })
    cache.set(key, formatter)
  }
  return formatter.format(typeof when === 'string' ? new Date(when) : when)
}

export function browserTimeZone(): string {
  return Intl.DateTimeFormat().resolvedOptions().timeZone
}

/** Every zone the picker offers. UTC is listed on its own; Intl only names Etc/UTC aliases. */
export function supportedTimeZones(): string[] {
  return ['UTC', ...Intl.supportedValuesOf('timeZone').filter((zone) => zone !== 'UTC')]
}
