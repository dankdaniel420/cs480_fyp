// Pure helpers for the demo incident injector; no imports so node's test runner loads it directly.

export type Scenario = 'batch-load' | 'io-contention' | 'memory-pressure'

export type Injection = {
  id: string
  host: string
  scenario: string
  status: 'pending' | 'delivered'
  file: string
  requested_at: string
  delivered_at: string | null
  bucket: string | null
  values: Record<string, number>
  clipped: string[]
}

type VerdictRef = { id: string; verdict: 'confirmed' | 'inconclusive'; source_id: string }

export const SCENARIOS: { value: Scenario; label: string; description: string }[] = [
  { value: 'batch-load', label: 'Batch load', description: 'CPU and load average surge' },
  { value: 'io-contention', label: 'I/O contention', description: 'Disk queue, wait and throughput' },
  { value: 'memory-pressure', label: 'Memory pressure', description: 'Memory used and swap up, free memory down' },
]

/** The verdict an injection caused (confirmed beats inconclusive), matched on `inject-<id>` in its source_id. */
export function verdictFor<V extends VerdictRef>(injection: Injection, verdicts: V[]): V | undefined {
  const matches = verdicts.filter((verdict) => verdict.source_id.includes(`inject-${injection.id}`))
  return matches.find((verdict) => verdict.verdict === 'confirmed') ?? matches[0]
}

/** Keep polling while any injection is undelivered or has no verdict yet. */
export function stillWaiting(injections: Injection[], verdicts: VerdictRef[]): boolean {
  return injections.some((injection) => injection.status === 'pending' || !verdictFor(injection, verdicts))
}
