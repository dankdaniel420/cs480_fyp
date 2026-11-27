// The geometry of the report's charts, as plain numbers. Imports nothing, so node --test can load it.

export type PartStyle = 'highlight' | 'bar' | 'hollow'
export type Part = { key: string; label: string; count: number; style: PartStyle }
export type Rect = { key: string; style: PartStyle; x: number; width: number }

/** A cell is this wide in a one-unit slot; the rest is the gap to the next cell. */
const CELL = 0.88
/** Above this many units a cell would be thinner than its gap, so the parts are drawn whole. */
const CELL_MAX_SCALE = 40
/** Between whole parts, as a share of the scale: 1 / 200. */
const GAP = 1 / 200

/**
 * The rectangles of one bar on an x axis counted in items, so a part of 3 is 3 wide. A bar of fewer than
 * `cellsBelow` items (and a scale of at most 40) is one cell per item, so it can be counted; any other bar is
 * one rect per part with a small gap before every part but the first. A part of 0 has no rect.
 */
export function splitRects(parts: Pick<Part, 'key' | 'count' | 'style'>[], scaleMax: number, cellsBelow: number): Rect[] {
  const total = parts.reduce((sum, part) => sum + part.count, 0)
  const rects: Rect[] = []
  let at = 0
  if (total > 0 && total < cellsBelow && scaleMax <= CELL_MAX_SCALE) {
    for (const part of parts) {
      for (let i = 0; i < part.count; i++) rects.push({ key: `${part.key}-${i}`, style: part.style, x: at++, width: CELL })
    }
    return rects
  }
  const gap = scaleMax * GAP
  for (const part of parts) {
    if (part.count > 0) {
      const lead = rects.length > 0 ? gap : 0
      rects.push({ key: part.key, style: part.style, x: at + lead, width: part.count - lead })
    }
    at += part.count
  }
  return rects
}

/** "warned of beforehand 3, no warning 1": the parts in order, for a screen reader. */
export function partsText(parts: Pick<Part, 'label' | 'count'>[]): string {
  return parts.map((part) => `${part.label.toLowerCase()} ${part.count}`).join(', ')
}

export type Column = { key: string; label: string; value: number | null; highlighted?: number; strong?: boolean; gapAfter?: boolean }

/** The tallest value (at least 1, so an all-zero chart has a scale) and each column's share of it; null stays null. */
export function columnHeights(values: (number | null)[]): { max: number; heights: (number | null)[] } {
  const max = Math.max(1, ...values.map((value) => value ?? 0))
  return { max, heights: values.map((value) => (value === null ? null : value / max)) }
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

/** The last day of a block that ends (exclusive) on `to`, day-first without the year: "2026-05-31" is "30 May". */
export function lastDayLabel(to: string): string {
  const [y, m, d] = to.split('-').map(Number)
  const last = new Date(Date.UTC(y, m - 1, d - 1))
  return `${last.getUTCDate()} ${MONTHS[last.getUTCMonth()]}`
}

/**
 * One column per week block, oldest first. The last `days / 7` are in the report's period (`strong`).
 * `pick` returns null for a week with nothing at all, which is drawn as "—" and no bar, not as 0.
 */
export function weekColumns<W extends { to_date: string }>(
  weeks: W[],
  days: number,
  pick: (week: W) => { value: number; highlighted?: number } | null,
): Column[] {
  const inPeriod = days / 7
  return weeks.map((week, index) => {
    const picked = pick(week)
    return {
      key: week.to_date,
      label: lastDayLabel(week.to_date),
      value: picked ? picked.value : null,
      ...(picked?.highlighted === undefined ? {} : { highlighted: picked.highlighted }),
      strong: index >= weeks.length - inPeriod,
    }
  })
}

/** "5, 12, 19" for a screen reader; a week with no data reads "no data". */
export function valuesText(values: (number | null)[]): string {
  return values.map((value) => (value === null ? 'no data' : String(value))).join(', ')
}

/** The width a stacked "10" over "Apr" needs at 12px, plus a little air. */
const LABEL_WIDTH = 26
/** Below this column pitch a share like "1 of 3" no longer fits on one line. */
const CELL_WIDTH = 34

export type AxisLabel = { day: string; month: string | null }

/**
 * The date labels a row of columns can carry at `pitch` px per column ("10 Apr", "1 May", day first). When they would
 * collide only every n-th is kept, counting back from the newest so the last column is always labelled, and the month
 * is written only on the first label and where it changes. A dropped label is null.
 */
export function thinLabels(labels: string[], pitch: number): (AxisLabel | null)[] {
  const step = Math.max(1, Math.ceil(LABEL_WIDTH / Math.max(pitch, 1)))
  let month: string | null = null
  return labels.map((label, index) => {
    if ((labels.length - 1 - index) % step !== 0) return null
    const [day, name = ''] = label.split(' ')
    const shown = name === month ? null : name
    month = name
    return { day, month: shown }
  })
}

/** A cell in a column too narrow for it breaks before "of": "1 of 3" becomes "1" over "of 3". */
export function compactCell(text: string, pitch: number): string {
  return pitch < CELL_WIDTH ? text.replace(' of ', '\nof ') : text
}

const LEAD_LABELS: Record<string, string> = { '<1h': 'Under 1 h', '1-2h': '1–2 h', '2-3h': '2–3 h', '3-4h': '3–4 h', '4h+': '4 h or more' }

/** Chart 3: "No warning" first and set apart, then the five warning bins in order; the bins are the highlight, the misses are not. */
export function leadColumns(histogram: { bin: string; count: number }[], notPredicted: number): Column[] {
  return [
    { key: 'none', label: 'No warning', value: notPredicted, gapAfter: true },
    ...histogram.map((b) => ({ key: b.bin, label: LEAD_LABELS[b.bin] ?? b.bin, value: b.count, highlighted: b.count })),
  ]
}
