// Joins the two clocks' groups (sites, hosts) into one row per name. Import-light so node --test can load it.
import type { PredictionGroup, ResponseGroup } from './ReportTypes.ts'

export type WhereRow = { key: string; prediction: PredictionGroup | null; response: ResponseGroup | null }

/**
 * One row per site or host named by either report, most breaches first, then most alerts, then by name.
 * `prediction` is null when the judge has no prediction figures: the rows are then the alert groups alone.
 */
export function whereRows(prediction: PredictionGroup[] | null, response: ResponseGroup[]): WhereRow[] {
  const keys = new Set([...(prediction ?? []).map((g) => g.key), ...response.map((g) => g.key)])
  const rows = [...keys].map((key) => ({
    key,
    prediction: prediction?.find((g) => g.key === key) ?? null,
    response: response.find((g) => g.key === key) ?? null,
  }))
  return rows.sort(
    (a, b) =>
      (b.prediction?.breaches ?? 0) - (a.prediction?.breaches ?? 0) ||
      (b.response?.confirmed ?? 0) - (a.response?.confirmed ?? 0) ||
      a.key.localeCompare(b.key),
  )
}
