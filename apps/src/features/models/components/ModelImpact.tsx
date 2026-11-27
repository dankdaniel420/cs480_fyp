import { usePolledData } from '../../../shared/lib/UsePolledData'
import { useFormatTime } from '../../../shared/lib/UseFormatTime'
import { formatNumber } from '../../../shared/lib/Utils'
import { ErrorState, LoadingState } from '../../../shared/ui/States'
import { holdoutLabelLine } from '../LabelLines'
import { fetchModelImpact, type ImpactSide } from '../ModelsApi'
import { formatRate } from '../Trend'

const ROWS: { label: string; cell: (side: ImpactSide) => string }[] = [
  { label: 'Host-buckets scored', cell: (s) => formatNumber(s.buckets) },
  { label: 'Precision', cell: (s) => formatRate(s.precision) },
  { label: 'Recall', cell: (s) => formatRate(s.recall) },
  { label: 'False-positive rate', cell: (s) => formatRate(s.fpr, 2) },
  { label: 'Caught / false alarms / missed', cell: (s) => `${s.tp} / ${s.fp} / ${s.fn}` },
]

/**
 * What promoting one version did: the model it replaced over the 7 days of data before its first bucket, against
 * this one over the 7 days from it, both scored against the rule labels. Read when the row opens, never polled.
 */
export function ModelImpact({ version }: { version: string }) {
  const when = useFormatTime()
  const impact = usePolledData(() => fetchModelImpact(version), 0, version)
  if (impact.error) return <ErrorState message={impact.error} onRetry={() => void impact.reload()} />
  if (impact.data === null) return <LoadingState label="Loading what this version did…" />
  const { before, after, labelled } = impact.data
  if (!before || !after) return <p className="text-sm text-ink-muted">{version} has not scored any data yet, so there is nothing to compare.</p>
  const labelLine = labelled === undefined ? null : holdoutLabelLine(labelled)
  return (
    <div className="max-w-3xl space-y-3" aria-label={`What ${version} did`}>
      <div className="overflow-x-auto">
        <table className="data-table">
          <caption className="sr-only">{`${version} against the model it replaced, scored against the rule labels`}</caption>
          <thead>
            <tr>
              <th><span className="sr-only">Figure</span></th>
              <th className="text-right">
                Before: {before.version ?? 'previous model'}
                <span className="block text-xs font-normal text-ink-muted">{when(before.from)} to {when(before.to)}</span>
              </th>
              <th className="text-right">
                After: {version}
                <span className="block text-xs font-normal text-ink-muted">{when(after.from)} to {when(after.to)}</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {ROWS.map((row) => (
              <tr key={row.label}>
                <td className="text-ink-muted">{row.label}</td>
                <td className="text-right text-ink">{row.cell(before)}</td>
                <td className="text-right text-ink">{row.cell(after)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-xs text-ink-muted">
        {after.complete ? 'Seven days of data on each side.' : 'The seven days after the change are still filling, so the right-hand column is partial.'} The two sides cover different days of data, so read them as what each model did, not as a controlled comparison.
      </p>
      {labelLine ? <p className="text-xs text-ink">When it was trained: {labelLine}</p> : null}
    </div>
  )
}
