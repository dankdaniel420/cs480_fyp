// The words around a label: the head start, what a label does, and the Overview reminder.
// Import-free so node --test can load it.

type HostLabels = { host: string; labels: number; needed: number }

/** "Breach followed at 16:00 · inferred": the readings' fact, never a label. `time` is already formatted. */
export function breachHint(time: string): string {
  return `Breach followed at ${time} · inferred`
}

/** The Real incident button says it is confirming something the readings already show. */
export function realButtonText(hasEvidence: boolean): string {
  return hasEvidence ? 'Confirm real incident' : 'Real incident'
}

/** A click on the pre-filled button is stored as a suggestion, any other as the operator's own call. */
export function basisFor(label: 'real_incident' | 'false_alarm', hasEvidence: boolean): 'operator' | 'suggested' {
  return label === 'real_incident' && hasEvidence ? 'suggested' : 'operator'
}

/** "Counts towards 4595's alarm line (4 of 10 labels needed) and the next retrain check." */
export function labelEffect(host: HostLabels | null): string | null {
  if (host === null) return null
  const progress = host.labels < host.needed ? `${host.labels} of ${host.needed} labels needed` : `${host.labels} labels, enough for a suggestion`
  return `Counts towards ${host.host}'s alarm line (${progress}) and the next retrain check.`
}

/** "5 alerts need a label"; null when none do, so the Overview says nothing. */
export function waitingText(waiting: number): string | null {
  if (waiting <= 0) return null
  return waiting === 1 ? '1 alert needs a label' : `${waiting} alerts need a label`
}
