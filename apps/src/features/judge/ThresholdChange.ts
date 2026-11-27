// States what a threshold change does. Import-free so node --test can load it.

/**
 * "0.80 → 0.70: more flags will be confirmed without a person." With the what-if sentence (WhatIf.ts) the confirm
 * repeats what the change would have done to the last 28 days.
 */
export function thresholdChangeText(from: number, to: number, whatIf?: string | null): string {
  const head = `${from.toFixed(2)} → ${to.toFixed(2)}`
  const text =
    to < from
      ? `${head}: more flags will be confirmed without a person.`
      : to > from
        ? `${head}: fewer flags will be confirmed, and more are left for a person.`
        : `${head}: no change.`
  return whatIf ? `${text} ${whatIf}` : text
}
