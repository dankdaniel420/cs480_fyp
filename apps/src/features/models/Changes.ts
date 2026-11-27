// The changes list on the scorecard (spec B3): threshold versions and model promotions, merged by time, newest first.
// Import-free so node --test can load it.

type PolicyRow = { version: number; policy: { confirm_threshold: number }; changed_by_name: string; reason: string; created_at: string }
type ModelRow = { version: string; promoted_at?: string | null; promoted_by?: string | null; promote_reason?: string | null }

export type Change = {
  kind: 'threshold' | 'model'
  /** Threshold version number, or model version name: what the link opens. */
  id: string
  at: string
  by: string
  title: string
  detail: string | null
}

/** The newest `limit` changes. `policies` is the whole history (a row's "from" is the version before it). */
export function mergeChanges(policies: PolicyRow[], models: ModelRow[], limit = 5): Change[] {
  const line = (version: number) => policies.find((p) => p.version === version)?.policy.confirm_threshold
  const thresholds = policies.map<Change>((p) => {
    const from = line(p.version - 1)
    const to = p.policy.confirm_threshold.toFixed(2)
    return {
      kind: 'threshold',
      id: String(p.version),
      at: p.created_at,
      by: p.changed_by_name,
      title: from === undefined ? `Threshold v${p.version}: confirm line ${to}` : `Threshold v${p.version}: confirm line ${from.toFixed(2)} to ${to}`,
      detail: p.reason || null,
    }
  })
  const promotions = models.flatMap<Change>((m) =>
    m.promoted_at ? [{ kind: 'model', id: m.version, at: m.promoted_at, by: m.promoted_by ?? 'unknown', title: `Promoted ${m.version}`, detail: m.promote_reason ?? null }] : [],
  )
  return [...thresholds, ...promotions].sort((a, b) => Date.parse(b.at) - Date.parse(a.at)).slice(0, limit)
}
