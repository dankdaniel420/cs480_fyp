import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useFormatTime } from '../../../shared/lib/UseFormatTime'
import { POLL_INTERVAL_MS, usePolledData } from '../../../shared/lib/UsePolledData'
import { Button } from '../../../shared/ui/Button'
import { EmptyState, ErrorState, LoadingState } from '../../../shared/ui/States'
import { useCan } from '../../auth/AuthStore'
import { fetchLabelQueue, fetchLabelSummary, submitFeedback, type FeedbackLabel, type QueueRow } from '../JudgeApi'
import { basisFor, breachHint, labelEffect, realButtonText } from '../Queue'

/**
 * Confirmed, resolved incidents of the last 28 days that nobody has labelled, newest first. One click labels a
 * row without leaving the list: the row goes at once and comes back with the error if the label fails.
 */
export function LabelQueue() {
  const formatTime = useFormatTime()
  const canFeedback = useCan('alerts:feedback')
  const queue = usePolledData(fetchLabelQueue, POLL_INTERVAL_MS)
  // Rows being labelled are hidden until the refreshed list confirms them gone.
  const [saving, setSaving] = useState<ReadonlySet<string>>(new Set())
  const [failed, setFailed] = useState<Record<string, string>>({})
  const [saved, setSaved] = useState<string | null>(null)

  const hide = (id: string, hidden: boolean) =>
    setSaving((current) => {
      const next = new Set(current)
      if (hidden) next.add(id)
      else next.delete(id)
      return next
    })

  async function label(row: QueueRow, choice: FeedbackLabel) {
    hide(row.incident_id, true)
    setFailed(({ [row.incident_id]: _cleared, ...rest }) => rest)
    try {
      await submitFeedback(row.lead_verdict_id, choice, null, basisFor(choice, row.evidence !== null))
    } catch (cause) {
      hide(row.incident_id, false)
      setFailed((current) => ({ ...current, [row.incident_id]: cause instanceof Error ? cause.message : 'Could not save the label' }))
      return
    }
    // What the label does, from the counts as they stand now; if they can't be read the label is still saved.
    const summary = await fetchLabelSummary(row.host).catch(() => null)
    setSaved([`Labelled ${row.host}.`, labelEffect(summary?.host ?? null)].filter(Boolean).join(' '))
    await queue.reload()
    hide(row.incident_id, false)
  }

  if (queue.data === null) {
    return queue.error ? (
      <ErrorState message={queue.error} hint="The judge service may be starting up or unreachable." onRetry={() => void queue.reload()} />
    ) : (
      <LoadingState label="Loading the incidents that need a label…" skeleton="table" slowHint="The judge service is slow to respond." />
    )
  }

  const rows = queue.data.rows.filter((row) => !saving.has(row.incident_id))
  if (rows.length === 0 && saved === null) {
    return <EmptyState title="Nothing needs a label" description="Confirmed alerts from the last 28 days appear here once they are resolved, until someone labels them." />
  }

  return (
    <section className="space-y-3" aria-label="Incidents that need a label">
      <p className="text-xs text-ink-muted">
        {Math.max(0, queue.data.waiting - saving.size)} waiting · confirmed and resolved in the last 28 days
        {canFeedback ? '' : ' · only operators and admins can label'}
      </p>
      {saved ? <p role="status" className="text-sm text-ink">{saved}</p> : null}
      {queue.error ? <p className="text-xs text-ink-muted" role="alert">{queue.error}. Showing what loaded before.</p> : null}
      {rows.length > 0 ? (
        <div className="overflow-x-auto">
          <table className="data-table">
            <caption className="sr-only">Resolved, confirmed incidents that need a label, newest first</caption>
            <thead>
              <tr>
                <th scope="col">Resolved</th>
                <th scope="col">Host</th>
                <th scope="col">Peak score</th>
                {canFeedback ? <th scope="col">Was it real?</th> : null}
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.incident_id}>
                  <td className="whitespace-nowrap text-ink-muted">{formatTime(row.resolved_at)}</td>
                  <td>
                    <Link className="font-semibold text-ink hover:underline" to={`/judge/incidents/${row.incident_id}`}>
                      {row.host}
                    </Link>
                    <p className="text-xs text-ink-muted">
                      <span className="capitalize">{row.sources.join(', ')}</span>
                      {row.evidence ? ` · ${breachHint(formatTime(row.evidence.breach_at))}` : ''}
                    </p>
                  </td>
                  <td className="font-semibold">{row.peak_score.toFixed(2)}</td>
                  {canFeedback ? (
                    <td>
                      <div className="flex flex-wrap gap-2">
                        <Button variant="secondary" size="sm" onClick={() => void label(row, 'real_incident')}>
                          {realButtonText(row.evidence !== null)}
                        </Button>
                        <Button variant="secondary" size="sm" onClick={() => void label(row, 'false_alarm')}>
                          False alarm
                        </Button>
                      </div>
                      {failed[row.incident_id] ? <p className="mt-1 text-xs text-critical" role="alert">{failed[row.incident_id]}</p> : null}
                    </td>
                  ) : null}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </section>
  )
}
