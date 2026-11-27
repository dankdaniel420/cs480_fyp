// Which forecast steps a chart draws. Import-free so node --test can load it.

/**
 * Only what is still ahead of the newest reading: forecasting trails it by a bucket while the next batch is computed,
 * and the forecast runs right of now. `showPast` keeps every step: a warning's forecast is drawn under the readings that
 * followed it.
 */
export function visibleSteps<T extends { t: number }>(steps: T[], now: number, showPast: boolean): T[] {
  return showPast ? steps : steps.filter((step) => step.t > now)
}
