// Date maths for the DatePicker. Dates are local-midnight `Date`s; strings are `YYYY-MM-DD`.

export function parseIso(iso: string): Date {
  const [y, m, d] = iso.split('-').map(Number)
  return new Date(y, m - 1, d)
}

export function isoDate(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

export function addDays(date: Date, days: number): Date {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate() + days)
}

/** Same day-of-month in another month, clamped to that month's last day (31 Jan + 1 -> 28 Feb). */
export function addMonths(date: Date, months: number): Date {
  const first = new Date(date.getFullYear(), date.getMonth() + months, 1)
  const last = new Date(first.getFullYear(), first.getMonth() + 1, 0).getDate()
  return new Date(first.getFullYear(), first.getMonth(), Math.min(date.getDate(), last))
}

export function isSameDay(a: Date, b: Date): boolean {
  return isoDate(a) === isoDate(b)
}

/** 42 dates (6 Monday-first weeks) covering `month` (0-11). */
export function monthGrid(year: number, month: number): Date[] {
  const first = new Date(year, month, 1)
  const offset = (first.getDay() + 6) % 7
  return Array.from({ length: 42 }, (_, i) => new Date(year, month, 1 - offset + i))
}

const part = (opts: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat('en-GB', opts)
const full = part({ day: 'numeric', month: 'short', year: 'numeric' })

export function formatDate(date: Date): string {
  return full.format(date)
}

/** "1 – 8 Nov 2026", "28 Oct – 8 Nov 2026" or "28 Dec 2025 – 3 Jan 2026". */
export function formatRange(start: Date, end: Date): string {
  if (isSameDay(start, end)) return formatDate(start)
  if (start.getFullYear() !== end.getFullYear()) return `${formatDate(start)} – ${formatDate(end)}`
  const day = part({ day: 'numeric' })
  if (start.getMonth() === end.getMonth()) return `${day.format(start)} – ${formatDate(end)}`
  const dayMonth = part({ day: 'numeric', month: 'short' })
  return `${dayMonth.format(start)} – ${formatDate(end)}`
}

export function formatMonth(date: Date): string {
  return part({ month: 'long', year: 'numeric' }).format(date)
}
