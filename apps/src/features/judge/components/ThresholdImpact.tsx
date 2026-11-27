import { usePolledData } from '../../../shared/lib/UsePolledData'
import { ErrorState, LoadingState } from '../../../shared/ui/States'
import { fetchPolicyImpact } from '../JudgeApi'
import { impactLines } from '../WhatIf'

/** What one saved version did, read when its history row is opened (never polled: a past change does not move). */
export function ThresholdImpact({ version }: { version: number }) {
  const impact = usePolledData(() => fetchPolicyImpact(version), 0, String(version))
  if (impact.error) return <ErrorState message={impact.error} onRetry={() => void impact.reload()} />
  if (impact.data === null) return <LoadingState label="Loading what this version did…" />
  return (
    <dl className="max-w-3xl" aria-label={`What version ${version} did`}>
      {impactLines(impact.data).map((line) => (
        <div key={line.title} className="border-b border-rule py-2 last:border-b-0">
          <dt className="text-ink-muted">{line.title}</dt>
          <dd className="mt-1 text-ink">{line.text}</dd>
        </div>
      ))}
    </dl>
  )
}
