// The promote verdict is decided by the monitoring service (evaluate.promote_verdict) and arrives on each
// version of GET /models with its reasons. The page only words it. Import-free so node --test can load it.

export type Verdict = 'better' | 'worse' | 'mixed'

export const verdictText: Record<Verdict, string> = { better: 'Better', worse: 'Worse', mixed: 'Mixed' }
