import { type FormEvent, useCallback, useState } from 'react'
import { Link } from 'react-router-dom'
import { useFormatTime } from '../../shared/lib/UseFormatTime'
import { POLL_INTERVAL_MS, usePolledData } from '../../shared/lib/UsePolledData'
import { formatNumber } from '../../shared/lib/Utils'
import { Button } from '../../shared/ui/Button'
import { PageHeader } from '../../shared/ui/PageHeader'
import { StatBlock } from '../../shared/ui/StatBlock'
import { StatusBadge } from '../../shared/ui/StatusBadge'
import { EmptyState, ErrorState, LoadingState } from '../../shared/ui/States'
import { useCan } from '../auth/AuthStore'
import { ReassignControl } from '../judge/components/ReassignControl'
import { ackDetail, howResolved, labelText, notLabelled, openCounts, orderResolved, resolvedSummary, snapshotLine } from './Handover'
import { createHandover, fetchHandoverSummary, fetchHandovers } from './HandoverApi'

const EARLIER = 5
const RESOLVED_SHOWN = 10

/** Hand the shift over: what happened since the last handover, who still has what, and a note for the next person. */
export function HandoverPage() {
  const formatTime = useFormatTime()
  const canWrite = useCan('alerts:acknowledge')
  const summary = usePolledData(fetchHandoverSummary, POLL_INTERVAL_MS)
  const handovers = usePolledData(useCallback(() => fetchHandovers(EARLIER + 1), []), POLL_INTERVAL_MS)
  const [note, setNote] = useState('')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [rowError, setRowError] = useState<string | null>(null)
  const [allResolved, setAllResolved] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setPending(true)
    setError(null)
    try {
      await createHandover(note)
      setNote('')
      await Promise.all([handovers.reload(), summary.reload()])
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not save the handover')
    }
    setPending(false)
  }

  // Reload either way: after a refusal the row should show who has the incident now.
  async function reassign(action: () => Promise<unknown>) {
    setRowError(null)
    try {
      await action()
    } catch (cause) {
      setRowError(cause instanceof Error ? cause.message : 'Could not reassign the incident')
    }
    await summary.reload()
  }

  const latest = handovers.data?.[0] ?? null
  const earlier = (handovers.data ?? []).slice(1, EARLIER + 1)
  const now = summary.data
  const counts = now ? openCounts(now.open) : null
  const ordered = orderResolved(now?.resolved ?? [])

  return (
    <div className="space-y-8">
      <PageHeader
        section="Shift"
        title="Handover"
        description="What the last shift left, what has happened since, and a note for the next one. All times are alert time."
      />

      {summary.error ? <ErrorState message={summary.error} hint="The judge service may be starting up or unreachable." onRetry={() => void summary.reload()} /> : null}
      {handovers.error ? <ErrorState message={handovers.error} onRetry={() => void handovers.reload()} /> : null}

      <section className="space-y-4" aria-labelledby="latest-handover">
        <h2 id="latest-handover" className="text-xl font-semibold text-ink">Latest handover</h2>
        {handovers.data === null && !handovers.error ? <LoadingState label="Loading the latest handover…" slowHint="The judge service is slow to respond." /> : null}
        {handovers.data !== null && latest === null ? (
          <EmptyState title="No handover yet" description="The first one is written below, once you have read what happened." />
        ) : null}
        {latest ? (
          <div className="bg-panel p-6">
            <p className="text-sm text-ink-muted">
              <span className="font-semibold text-ink">{latest.by_name}</span> handed over at {formatTime(latest.created_at)} · alert time
            </p>
            <p className="mt-3 text-sm whitespace-pre-wrap text-ink wrap-anywhere">{latest.note}</p>
            <p className="mt-3 text-xs text-ink-muted">{snapshotLine(latest.summary)} · as it stood then</p>
          </div>
        ) : null}
      </section>

      {summary.data === null && !summary.error ? <LoadingState label="Loading what happened since…" skeleton="stats" slowHint="The judge service is slow to respond." /> : null}

      {now && counts ? (
        <>
          <section className="space-y-4 border-t border-rule pt-6" aria-labelledby="since-then">
            <div>
              <h2 id="since-then" className="text-xl font-semibold text-ink">Since then</h2>
              <p className="mt-1 text-xs text-ink-muted">Since {formatTime(now.since)} · alert time</p>
            </div>
            <div className="grid grid-cols-2 gap-8 lg:grid-cols-4">
              <StatBlock label="Confirmed alerts" value={formatNumber(now.totals.confirmed)} />
              <StatBlock label="Acknowledged" value={formatNumber(now.totals.acknowledged)} detail={ackDetail(now.totals)} />
              <StatBlock
                label="Still open"
                value={formatNumber(counts.open)}
                detail={`${formatNumber(counts.unowned)} with no owner`}
                tone={counts.unowned > 0 ? 'critical' : undefined}
              />
              <StatBlock label="Not labelled yet" value={formatNumber(notLabelled(now.totals))} />
            </div>
          </section>

          <section className="space-y-4 border-t border-rule pt-6" aria-labelledby="open-now">
            <h2 id="open-now" className="text-xl font-semibold text-ink">Open now</h2>
            {rowError ? <ErrorState message={rowError} /> : null}
            {now.open.length === 0 ? (
              <p className="text-sm text-ink-muted">No incidents are open.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="data-table">
                  <caption className="sr-only">Open incidents</caption>
                  <thead>
                    <tr>
                      <th scope="col">Host</th>
                      <th scope="col">Severity</th>
                      <th scope="col">Owner</th>
                      <th scope="col">Opened · alert time</th>
                      <th scope="col">Newest comment</th>
                      {canWrite ? <th scope="col">Reassign</th> : null}
                    </tr>
                  </thead>
                  <tbody>
                    {now.open.map((row) => (
                      <tr key={row.incident_id}>
                        <td>
                          <Link className="font-semibold text-ink hover:underline" to={`/judge/incidents/${row.incident_id}`}>{row.host}</Link>
                        </td>
                        <td>
                          <StatusBadge tone={row.severity === 'confirmed' ? 'critical' : 'warning'}>{row.severity === 'confirmed' ? 'Confirmed' : 'Inconclusive'}</StatusBadge>
                        </td>
                        <td>
                          {row.owner_name ?? <StatusBadge tone={row.severity === 'confirmed' ? 'critical' : 'neutral'}>Unowned</StatusBadge>}
                          {row.snooze ? <p className="text-xs text-ink-muted">Snoozed until {formatTime(row.snooze.until, 'time')} · alert time</p> : null}
                        </td>
                        <td className="text-ink-muted">{formatTime(row.opened_at)}</td>
                        <td className="max-w-[28ch] text-ink-muted" title={row.last_comment ? `${row.last_comment_by ?? 'Someone'}: ${row.last_comment}` : undefined}>
                          <span className="line-clamp-2 wrap-anywhere">{row.last_comment ?? '—'}</span>
                        </td>
                        {canWrite ? (
                          <td className="min-w-44">
                            <ReassignControl incidentId={row.incident_id} run={reassign} />
                          </td>
                        ) : null}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="space-y-4 border-t border-rule pt-6" aria-labelledby="resolved-since">
            <h2 id="resolved-since" className="text-xl font-semibold text-ink">Resolved since</h2>
            {now.resolved.length === 0 ? (
              <p className="text-sm text-ink-muted">Nothing was resolved in this period.</p>
            ) : (
              <>
              <p className="text-sm text-ink-muted">{resolvedSummary(now.resolved)}</p>
              <div className="overflow-x-auto">
                <table className="data-table">
                  <caption className="sr-only">Incidents resolved since the last handover</caption>
                  <thead>
                    <tr>
                      <th scope="col">Host</th>
                      <th scope="col">Resolved · alert time</th>
                      <th scope="col">How</th>
                      <th scope="col">Label</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(allResolved ? ordered : ordered.slice(0, RESOLVED_SHOWN)).map((row) => (
                      <tr key={row.incident_id}>
                        <td>
                          <Link className="font-semibold text-ink hover:underline" to={`/judge/incidents/${row.incident_id}`}>{row.host}</Link>
                        </td>
                        <td className="whitespace-nowrap text-ink-muted">{formatTime(row.resolved_at)}</td>
                        <td>{howResolved(row)}</td>
                        <td>{labelText(row.label)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {ordered.length > RESOLVED_SHOWN && !allResolved ? (
                <Button variant="ghost" size="sm" onClick={() => setAllResolved(true)}>Show all {ordered.length}</Button>
              ) : null}
              </>
            )}
          </section>

          <section className="space-y-4 border-t border-rule pt-6" aria-labelledby="snoozed-hosts">
            <h2 id="snoozed-hosts" className="text-xl font-semibold text-ink">Snoozed hosts</h2>
            {now.snoozed.length === 0 ? (
              <p className="text-sm text-ink-muted">No hosts are snoozed.</p>
            ) : (
              <dl>
                {now.snoozed.map((snooze) => (
                  <div key={snooze.host} className="grid grid-cols-1 sm:grid-cols-[minmax(160px,320px)_1fr]">
                    <dt className="pt-2 text-ink-muted wrap-anywhere sm:border-b sm:border-rule sm:py-2 sm:pr-4">{snooze.host}</dt>
                    <dd className="border-b border-rule pb-2 wrap-anywhere sm:py-2">
                      Until {formatTime(snooze.until)} · alert time, by {snooze.by_name}: {snooze.reason}
                    </dd>
                  </div>
                ))}
              </dl>
            )}
          </section>
        </>
      ) : null}

      {canWrite ? (
        <section className="space-y-2 border-t border-rule pt-6" aria-labelledby="hand-over">
          <h2 id="hand-over" className="text-xl font-semibold text-ink">Hand over</h2>
          <form className="space-y-2" onSubmit={submit}>
            <label className="eyebrow block" htmlFor="handover-note">Note for the next shift</label>
            <textarea
              id="handover-note"
              className="input h-auto min-h-24 cursor-text py-2"
              maxLength={2000}
              required
              value={note}
              onChange={(event) => setNote(event.target.value)}
            />
            <Button type="submit" disabled={pending || note.trim() === ''}>Hand over</Button>
            {error ? <ErrorState message={error} /> : null}
          </form>
        </section>
      ) : null}

      {earlier.length > 0 ? (
        <section className="space-y-2 border-t border-rule pt-6" aria-labelledby="earlier-handovers">
          <h2 id="earlier-handovers" className="text-xl font-semibold text-ink">Earlier handovers</h2>
          <ul>
            {earlier.map((handover) => (
              <li key={handover.id} className="border-b border-rule py-2">
                <p className="text-sm text-ink">
                  <span className="font-semibold">{handover.by_name}</span> · {formatTime(handover.created_at)} · alert time
                </p>
                <p className="mt-1 text-sm whitespace-pre-wrap text-ink-muted wrap-anywhere">{handover.note}</p>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </div>
  )
}
