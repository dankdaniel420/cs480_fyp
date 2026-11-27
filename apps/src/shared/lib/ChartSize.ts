// Width-to-layout helpers shared by the SVG charts. Pure and import-free so node --test can load them.
// Charts draw in real pixels (1 viewBox unit = 1 px) at their container's measured width, so 12 px text stays 12 px.

/** Width used before the first measurement (and if the container reports none). */
export const FALLBACK_WIDTH = 640

/** The width to draw at: the measured one, or the fallback while unmeasured or collapsed to nothing. */
export function usableWidth(measured: number | null): number {
  return measured !== null && measured >= 1 ? Math.floor(measured) : FALLBACK_WIDTH
}

/** Height that grows with width by `ratio`, kept within [min, max] px. */
export function chartHeight(width: number, ratio: number, min: number, max: number): number {
  return Math.round(Math.max(min, Math.min(max, width * ratio)))
}

/** Estimated width of one 12 px character, rounded up so a label is never wider than its estimate. */
export const CHAR_PX = 7.4

export type Tick = { x: number; text: string; anchor: 'start' | 'middle' | 'end' }

const span = (t: Tick): [number, number] => {
  const w = t.text.length * CHAR_PX
  return t.anchor === 'start' ? [t.x, t.x + w] : t.anchor === 'end' ? [t.x - w, t.x] : [t.x - w / 2, t.x + w / 2]
}

/** The ticks, in priority order, that can be drawn without touching one another (`gap` px apart) or leaving [0, width]. */
export function fitTicks(ticks: Tick[], width: number, gap = 8): Tick[] {
  const kept: Tick[] = []
  for (const tick of ticks) {
    const [l, r] = span(tick)
    if (l < 0 || r > width) continue
    if (kept.every((k) => { const [kl, kr] = span(k); return r + gap <= kl || kr + gap <= l })) kept.push(tick)
  }
  return kept
}

/** Smallest step (1, 2, 5, 10 of `intervals`) at which labels `labelPx` wide fit `pitch` px apart. */
export function evenStep(intervals: number, pitch: number, labelPx: number, gap = 8): number {
  for (const step of [1, 2, 5, 10]) if (intervals % step === 0 && step * pitch >= labelPx + gap) return step
  return intervals
}
