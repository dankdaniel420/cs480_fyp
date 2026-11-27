// Per-host threshold lines: merging an override and the sentences about it.
// Import-free so node --test can load it.

export type HostSuggestion = {
  host: string
  current_threshold: number
  suggested_threshold: number | null
  labels_used: number
  real_incident_labels: number
  false_alarm_labels: number
  labelled_alerts_before: number
  labelled_alerts_after: number
  expected_alert_count_change: number
  diagnostic: string | null
}

// ponytail: the judge's default `min_labels`; the API does not send it, so keep in step with SuggestionParams.
export const MIN_LABELS = 10

/** A copy of the overrides with one host's line set; the others are kept. */
export function withOverride(overrides: Record<string, number>, host: string, threshold: number): Record<string, number> {
  return { ...overrides, [host]: threshold }
}

/** A copy without the host: it falls back to the global line. */
export function withoutOverride(overrides: Record<string, number>, host: string): Record<string, number> {
  return Object.fromEntries(Object.entries(overrides).filter(([key]) => key !== host))
}

/** The reason the judge's history records for an applied suggestion. */
export function applyReason(labels: number): string {
  return `operator feedback: ${labels} labels`
}

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`

/** "12 labels: 9 real, 3 false alarms · 3 fewer false alarms, no real incident lost" */
export function evidenceText(s: HostSuggestion): string {
  const labels = `${plural(s.labels_used, 'label', 'labels')}: ${s.real_incident_labels} real, ${plural(s.false_alarm_labels, 'false alarm', 'false alarms')}`
  if (s.labels_used < MIN_LABELS && s.suggested_threshold === null) return `${s.labels_used} of ${MIN_LABELS} labels needed`
  if (s.suggested_threshold === null) return `${labels} · ${s.diagnostic ?? 'no suggestion'}`
  const fewer = Math.max(0, -s.expected_alert_count_change)
  const effect = `${fewer} fewer false ${fewer === 1 ? 'alarm' : 'alarms'}`
  // A suggestion with a diagnostic has no real incident to protect; say so rather than claim safety.
  return `${labels} · ${effect}${s.diagnostic ? `; ${s.diagnostic}` : ', no real incident lost'}`
}

/** Offered with a button only when it has a line and nothing to caveat. */
export function canApply(s: HostSuggestion): boolean {
  return s.suggested_threshold !== null && !s.diagnostic
}
