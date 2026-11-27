/** What the Handover page says about a summary: the four numbers, the labels, the 24-hour rule. Pure: no imports. */

export type Label = 'real_incident' | 'false_alarm' | null

type Totals = { confirmed: number; labelled: number; acknowledged: number; median_ack_minutes: number | null }
type OpenRow = { owner_name: string | null }
type ResolvedRow = { resolution: 'quiet' | 'manual'; resolved_by_name: string | null }

/** The product's one term for an unlabelled alert. A breach that followed it is a separate fact, never a label. */
export const NOT_LABELLED = 'Not labelled yet'

export function labelText(label: Label): string {
  return label === 'real_incident' ? 'Real incident' : label === 'false_alarm' ? 'False alarm' : NOT_LABELLED
}

/** Confirmed alerts in the window that nobody has labelled. */
export function notLabelled(totals: Pick<Totals, 'confirmed' | 'labelled'>): number {
  return Math.max(0, totals.confirmed - totals.labelled)
}

export function ackDetail(totals: Pick<Totals, 'median_ack_minutes'>): string {
  return totals.median_ack_minutes === null ? '—' : `median ${totals.median_ack_minutes} min`
}

/** Every open incident now, and how many of them have nobody on them. */
export function openCounts(open: OpenRow[]): { open: number; unowned: number } {
  return { open: open.length, unowned: open.filter((row) => row.owner_name === null).length }
}

export function howResolved(row: ResolvedRow): string {
  return row.resolution === 'manual' ? `Resolved by ${row.resolved_by_name ?? 'someone'}` : 'Went quiet'
}

/** One line of a handover's numbers as its author saw them. */
export function snapshotLine(summary: { totals: Totals; open: OpenRow[] }): string {
  const { totals, open } = summary
  return [
    `${totals.confirmed} confirmed`,
    `${totals.acknowledged} acknowledged`,
    `${open.length} still open`,
    `${notLabelled(totals)} ${NOT_LABELLED.toLowerCase()}`,
  ].join(' · ')
}

type Resolved = { resolution: 'quiet' | 'manual'; label: Label; resolved_at: string }

/** Rows the next shift should look at: closed by a person, or labelled. The judge sends no resolution note here. */
function needsEye(row: Resolved): boolean {
  return row.resolution === 'manual' || row.label !== null
}

/** Those first, then newest first within each group. Does not change the input. */
export function orderResolved<T extends Resolved>(rows: T[]): T[] {
  return [...rows].sort((a, b) => Number(needsEye(b)) - Number(needsEye(a)) || Date.parse(b.resolved_at) - Date.parse(a.resolved_at))
}

/** "64 resolved: 3 by a person, 61 went quiet; 64 not labelled yet". */
export function resolvedSummary(rows: Resolved[]): string {
  const byPerson = rows.filter((row) => row.resolution === 'manual').length
  const unlabelled = rows.filter((row) => row.label === null).length
  return `${rows.length} resolved: ${byPerson} by a person, ${rows.length - byPerson} went quiet; ${unlabelled} ${NOT_LABELLED.toLowerCase()}`
}

const DAY_MS = 24 * 3_600_000

/** The Overview links to the latest handover only while it is under 24 hours old. */
export function isFresh(createdAt: string, now: number): boolean {
  const age = now - Date.parse(createdAt)
  return age < DAY_MS
}
