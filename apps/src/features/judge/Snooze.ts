// A snoozed host's incidents stay in every list and in the fleet health numbers, but they are not
// asking anyone to act: they leave "Needs action" and "Needs an owner".

type Snoozable = { snooze?: { until: string } | null }

/** The judge sends only active snoozes; this also covers one that ran out while the page was open. */
export function isSnoozed(incident: Snoozable, now: number): boolean {
  return incident.snooze != null && Date.parse(incident.snooze.until) > now
}

/** Open, confirmed, nobody on it, and its host not snoozed. */
export function needsOwner(incident: Snoozable & { status: string; severity: string; acknowledgement: unknown }, now: number): boolean {
  return incident.status === 'open' && incident.severity === 'confirmed' && !incident.acknowledgement && !isSnoozed(incident, now)
}
