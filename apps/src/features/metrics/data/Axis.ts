export type Axis = { min: number; max: number; ticks: number[]; decimals: number }

// Nearest 1-2-5 x 10^k to x.
function niceStep(x: number) {
  const power = 10 ** Math.floor(Math.log10(x))
  const fraction = x / power
  return (fraction < 1.5 ? 1 : fraction < 3 ? 2 : fraction < 7 ? 5 : 10) * power
}

// A y axis for data between `low` and `high`: a 1-2-5 step giving about 4-6 ticks,
// the domain snapped to multiples of it, and labels with just enough decimals that
// neighbours differ. A nearly flat series gets a minimum span (2% of its size) so
// noise is not stretched to fill the chart. Data that is never negative never goes below 0, and
// data within a hard `ceiling` (100 for a percentage) never runs past it.
export function niceAxis(low: number, high: number, ceiling?: number): Axis {
  const middle = (low + high) / 2
  const minimumSpan = low === 0 && high === 0 ? 1 : Math.max(Math.abs(middle) * 0.02, 0.01)
  const span = Math.max(high - low, minimumSpan)
  const padding = span * 0.12
  let lower = middle - span / 2 - padding
  let upper = middle + span / 2 + padding
  if (low >= 0) lower = Math.max(0, lower)
  if (ceiling !== undefined && high <= ceiling) upper = Math.min(ceiling, upper)

  const step = niceStep((upper - lower) / 4)
  const first = Math.floor(lower / step + 1e-9)
  let last = Math.ceil(upper / step - 1e-9)
  if (ceiling !== undefined && high <= ceiling) last = Math.min(last, Math.floor(ceiling / step + 1e-9))
  const decimals = Math.min(4, Math.max(0, -Math.floor(Math.log10(step) + 1e-9)))
  const ticks = Array.from({ length: last - first + 1 }, (_, index) => Number(((first + index) * step).toFixed(6)))
  return { min: ticks[0], max: ticks[ticks.length - 1], ticks, decimals }
}
