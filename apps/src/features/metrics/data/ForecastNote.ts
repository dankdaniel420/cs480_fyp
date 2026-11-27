// Why a forecast median that reaches the breach line is not counted in the chance, and where the warning-window label
// goes. Pure and import-free so node --test can load it.

/** Hours after "now" that the breach chance and the warnings look ahead, when the forecast doesn't say. */
export const WARNING_WINDOW_H = 4

const STEP_MS = 15 * 60_000

type Step = { t: number; p50: number }

/**
 * One short line when the median reaches `line` but not as a sustained breach inside the window, else null. The
 * forecasting service counts a breach only when `sustain` 15-minute steps in a row are over the line; the chance and
 * the warnings only look `windowH` hours ahead of `now`. `format` words a time as the chart's axis does.
 * Nothing is said while the newest reading is already over the line: that is a breach, not a forecast.
 */
export function crossingNote(o: {
  steps: Step[]
  line: number
  sustain: number
  windowH: number
  now: number
  current: number
  format: (t: number) => string
}): string | null {
  const { steps, line, sustain, windowH, now, current, format } = o
  if (current >= line) return null
  const end = now + windowH * 3_600_000
  // Runs of consecutive steps with the median at or over the line.
  const runs: Step[][] = []
  for (const step of steps) {
    const last = runs.at(-1)?.at(-1)
    if (step.p50 < line) runs.push([])
    else if (last && step.t - last.t === STEP_MS) runs.at(-1)!.push(step)
    else runs.push([step])
  }
  const over = runs.filter((run) => run.length > 0)
  // A sustained run that fits inside the window is what the chip counts.
  if (over.some((run) => run.filter((s) => s.t <= end).length >= sustain)) return null
  const run = over[0]
  if (!run) return null
  if (run.length < sustain) {
    return `Forecast touches the line for ${run.length * 15} min around ${format(run[0].t)}: a brief spike, not a sustained breach (${sustain * 15} min or more)`
  }
  // Sustained, but only once it is past the window: name the first step outside it.
  return `Forecast crosses the line around ${format(Math.max(run[0].t, run.find((s) => s.t > end)!.t))}, after the ${windowH} h warning window`
}

/** Why a chance rests on repeating spikes, under the chance chip; null unless it does and at least one reading is over the line. */
export function recurrenceNote(basis: string | null | undefined, recentOver: number | null | undefined): string | null {
  if (basis !== 'recurrence' || !recentOver || recentOver < 1) return null
  return `From ${recentOver} of the last 16 readings at or over the line. The forecast band does not show these spikes.`
}

type Box = { left: number; right: number }

/**
 * The first of `texts` (longest first) that fits between `x` and `max` without touching any of `avoid`, as a label
 * starting at `x`; null when none does (the legend still names the band).
 */
export function windowLabel(x: number, texts: string[], charPx: number, max: number, avoid: Box[]): { text: string; x: number } | null {
  for (const text of texts) {
    const right = x + text.length * charPx
    if (right <= max && !avoid.some((b) => x < b.right + 6 && b.left < right + 6)) return { text, x }
  }
  return null
}
