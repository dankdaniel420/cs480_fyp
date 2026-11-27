// Where the breach-line label goes so it never sits on the "flagged" label. Pure and import-free so node --test can load it.

type Box = { left: number; right: number; y: number }

const LINE = 14 // a 12 px label's height plus a pixel of air

const clash = (a: Box, b: Box) => a.left < b.right && b.left < a.right && Math.abs(a.y - b.y) < LINE

/**
 * Baseline y of a label for a line at `lineY`: above the line (5 px clear of it) unless that would leave the chart
 * (above `minY`) or land on an `other` label, and then just below the line.
 */
export function lineLabelY(lineY: number, left: number, right: number, minY: number, other: Box | Box[] | null): number {
  const above = lineY - 5
  if (above - 12 >= minY && ![other ?? []].flat().some((o) => clash({ left, right, y: above }, o))) return above
  return lineY + LINE
}
