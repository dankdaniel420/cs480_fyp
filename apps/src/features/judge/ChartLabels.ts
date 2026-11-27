// Where the histogram's text goes so that none of it overlaps anything. Pure and import-free so node --test can load it.
// Everything is in the chart's own units (the SVG viewBox); a character is estimated at `CHAR` units wide.

/** Estimated width of one 12 px character, semibold, rounded up so a label is never wider than its box. */
export const CHAR = 7.4
const GAP = 5 // between a line and its label
const PAD = 6 // between two labels

export type Tone = 'confirm' | 'candidate' | 'both'
export type LineLabel = { tone: Tone; text: string; left: number; width: number; row: 0 | 1 }

type Side = 'right' | 'left'

const overlap = (a: LineLabel, b: LineLabel) => a.left < b.left + b.width + PAD && b.left < a.left + a.width + PAD

/** One label for a line at `x`: the longest wording that fits in [min, max], on the preferred side unless it runs out. */
function place(tone: Tone, x: number, texts: string[], side: Side, row: 0 | 1, min: number, max: number): LineLabel {
  const text = texts.find((t) => t.length * CHAR <= max - min) ?? texts.at(-1)!
  const width = text.length * CHAR
  let left = side === 'right' ? x + GAP : x - GAP - width
  if (side === 'right' && left + width > max) left = x - GAP - width
  if (side === 'left' && left < min) left = x + GAP
  return { tone, text, width, row, left: Math.max(min, Math.min(left, max - width)) }
}

/**
 * Labels for the confirm line and, when there is one, the candidate line, in a band above the plot with two rows.
 * Equal lines get one combined label. Otherwise the candidate goes on the same row if it fits beside the confirm label
 * (to the right of its line, else to the left), and on the second row if not. Every label is inside [min, max].
 */
export function placeLabels(o: {
  confirm: { x: number; value: string }
  candidate: { x: number; value: string } | null
  min: number
  max: number
}): LineLabel[] {
  const { confirm, candidate, min, max } = o
  const first = place('confirm', confirm.x, [`Confirm line ${confirm.value}`, `Line ${confirm.value}`, confirm.value], 'right', 0, min, max)
  if (!candidate) return [first]
  if (Math.abs(candidate.x - confirm.x) < 0.5) {
    return [place('both', confirm.x, [`Confirm and candidate ${confirm.value}`, `Both ${confirm.value}`, confirm.value], 'right', 0, min, max)]
  }
  const texts = [`Candidate ${candidate.value}`, `Cand. ${candidate.value}`, candidate.value]
  for (const side of ['right', 'left'] as const) {
    const same = place('candidate', candidate.x, texts, side, 0, min, max)
    if (!overlap(first, same)) return [first, same]
  }
  return [first, place('candidate', candidate.x, texts, 'right', 1, min, max)]
}

export type ValueLabel = { x: number; y: number; text: string }

/**
 * The bar value labels that can be drawn without touching one another or leaving [0, width]. A dropped value is still
 * in the table view. Earlier (leftmost) labels win; labels on different rows (more than a line apart) never collide.
 */
export function placeValues(labels: ValueLabel[], width: number): ValueLabel[] {
  const kept: ValueLabel[] = []
  for (const label of [...labels].sort((a, b) => a.x - b.x)) {
    const half = (label.text.length * CHAR) / 2
    if (label.x - half < 0 || label.x + half > width) continue
    const clash = kept.some((k) => Math.abs(k.y - label.y) < 14 && Math.abs(k.x - label.x) < half + (k.text.length * CHAR) / 2 + 2)
    if (!clash) kept.push(label)
  }
  return kept
}
