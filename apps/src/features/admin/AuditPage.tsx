import { ChevronLeft, ChevronRight, ScrollText } from 'lucide-react'
import { type FormEvent, useCallback, useState } from 'react'
import { Link } from 'react-router-dom'
import { isoDate } from '../../shared/lib/Calendar'
import { useFormatTime } from '../../shared/lib/UseFormatTime'
import { usePolledData } from '../../shared/lib/UsePolledData'
import { Button } from '../../shared/ui/Button'
import { PageHeader } from '../../shared/ui/PageHeader'
import { StatusBadge } from '../../shared/ui/StatusBadge'
import { EmptyState, ErrorState, LoadingState } from '../../shared/ui/States'
import { DatePicker } from '../../shared/ui/DatePicker'
import { Select } from '../../shared/ui/Select'
import { type AuditEvent, type AuditFilters, fetchAudit } from './AdminApi'

const PAGE_SIZE = 50
const AUDIT_POLL_MS = 60_000

const ACTIONS: Record<string, string> = {
  'alert.acknowledge': 'Acknowledged alert',
  'alert.unacknowledge': 'Un-acknowledged alert',
  'alert.feedback': 'Labelled alert',
  'incident.resolve': 'Resolved incident',
  'incident.comment': 'Commented on incident',
  'incident.assign': 'Reassigned incident',
  'incident.reopen': 'Reopened incident',
  'incident.snooze': 'Snoozed a host',
  'incident.unsnooze': 'Ended a snooze',
  'handover.create': 'Handed over the shift',
  'threshold.update': 'Changed thresholds',
  'user.create': 'Created user',
  'rca.rate': 'Rated root cause',
  'user.update': 'Changed user',
  'auth.password_change': 'Changed own password',
  'session.revoke': 'Signed out a session',
  'session.revoke_all': 'Signed out everywhere',
  'model.retrain': 'Started a retrain',
  'model.promote': 'Promoted a model',
  'demo.inject': 'Simulated an incident',
  'demo.scenario': 'Started a breach scenario',
  'demo.reset': 'Reset the demo',
  'authz.denied': 'Refused (no permission)',
}

/** Where a target lives in the app, so an entry leads to the thing it changed. */
function targetHref(type: string | null, id: string): string | null {
  switch (type) {
    case 'incident': return `/judge/incidents/${encodeURIComponent(id)}`
    case 'verdict': return `/judge/${encodeURIComponent(id)}`
    case 'host': return `/metrics?host=${encodeURIComponent(id)}`
    case 'policy': return '/thresholds'
    case 'model': return '/models'
    case 'user': return '/users'
    default: return null
  }
}

const ACTION_OPTIONS = [{ value: 'all', label: 'All actions' }, ...Object.entries(ACTIONS).map(([value, label]) => ({ value, label }))]

const OUTCOME_TONE = {
  success: 'positive',
  denied: 'critical',
  failed: 'warning',
} as const

const EMPTY: AuditFilters = { actor: '', action: '', from: '', to: '' }

/** The detail worth reading at a glance: changes, reasons and notes, not ids. */
function summary(event: AuditEvent) {
  const { before, after, reason, note, label, rating, correct_cause, permission, username, status } = event.detail as Record<string, unknown>
  const parts: string[] = []
  if (username) parts.push(String(username))
  if (after !== undefined) parts.push(before === undefined ? JSON.stringify(after) : `${JSON.stringify(before)} → ${JSON.stringify(after)}`)
  if (label) parts.push(String(label))
  if (rating) parts.push(correct_cause ? `${rating}, was ${correct_cause}` : String(rating))
  if (reason) parts.push(`“${reason}”`)
  if (note) parts.push(`“${note}”`)
  if (permission) parts.push(`needs ${permission}`)
  if (status && event.outcome !== 'success') parts.push(`HTTP ${status}`)
  return parts.join(' · ')
}

function AuditTarget({ type, id }: { type: string | null; id: string }) {
  const href = targetHref(type, id)
  const text = `${type}: ${id}`
  return (
    <p className="max-w-56 truncate text-xs text-ink-muted" title={id}>
      {href ? <Link className="hover:text-ink hover:underline" to={href}>{text}</Link> : text}
    </p>
  )
}

export function AuditPage() {
  const formatTime = useFormatTime()
  const [form, setForm] = useState<AuditFilters>(EMPTY)
  const [filters, setFilters] = useState<AuditFilters>(EMPTY)
  const [offset, setOffset] = useState(0)
  const audit = usePolledData(
    useCallback(() => fetchAudit(filters, offset, PAGE_SIZE), [filters, offset]),
    AUDIT_POLL_MS,
    JSON.stringify([filters, offset]),
  )
  const total = audit.data?.total ?? 0

  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setFilters({ ...form, actor: form.actor.trim() })
    setOffset(0)
  }

  return (
    <div className="space-y-8">
      <PageHeader
        section="Administration"
        title="Audit log"
        description={<span>Every change made through Sentinel and every refused attempt, newest first. Entries can't be edited or deleted.</span>}
      />

      <form className="grid gap-4 md:grid-cols-[1fr_14rem_16rem_auto] md:items-end" onSubmit={apply} aria-label="Filter the audit log">
        <label className="block eyebrow" htmlFor="audit-actor">
          User
          <input id="audit-actor" className="input mt-2 h-10" placeholder="Username" value={form.actor} onChange={(event) => setForm({ ...form, actor: event.target.value })} />
        </label>
        <div>
          <span className="eyebrow mb-2 block">Action</span>
          <Select label="Action" value={form.action || 'all'} options={ACTION_OPTIONS} onChange={(action) => setForm({ ...form, action: action === 'all' ? '' : action })} />
        </div>
        <DatePicker mode="range" label="Date range" value={{ from: form.from, to: form.to }} onChange={(range) => setForm({ ...form, ...range })} max={isoDate(new Date())} />
        <Button type="submit">Apply</Button>
      </form>

      {audit.error ? <ErrorState message={audit.error} onRetry={() => void audit.reload()} /> : null}
      {audit.data === null && !audit.error ? <LoadingState label="Loading the audit log…" skeleton="table" slowHint="The gateway is slow to respond." /> : null}
      {audit.data && total === 0 ? <EmptyState title="No entries" description="Nothing matches these filters yet." /> : null}

      {audit.data && total > 0 ? (
        <section aria-label="Audit entries">
          <div className="overflow-x-auto">
            <table className="data-table">
              <thead>
                <tr>
                  <th>When</th>
                  <th>Who</th>
                  <th>Action</th>
                  <th>Outcome</th>
                  <th>Detail</th>
                </tr>
              </thead>
              <tbody>
                {audit.data.items.map((event) => (
                  <tr key={event.id} className="align-top">
                    <td className="whitespace-nowrap text-ink-muted">{formatTime(event.occurred_at)}</td>
                    <td>
                      <p className="font-semibold text-ink">{event.actor_username ?? '—'}</p>
                      <p className="text-xs capitalize text-ink-muted">{event.actor_role}</p>
                    </td>
                    <td className="text-ink">
                      {ACTIONS[event.action] ?? event.action}
                      {event.target_id ? <AuditTarget type={event.target_type} id={event.target_id} /> : null}
                    </td>
                    <td><StatusBadge tone={OUTCOME_TONE[event.outcome]} className="capitalize">{event.outcome}</StatusBadge></td>
                    <td className="text-ink-muted">{summary(event)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="mt-4 flex items-center justify-between gap-4 text-sm text-ink-muted">
            <p className="flex items-center gap-2"><ScrollText aria-hidden="true" size={16} strokeWidth={1.5} />{offset + 1}–{Math.min(offset + PAGE_SIZE, total)} of {total}</p>
            <div className="flex gap-2">
              <Button variant="secondary" className="h-9" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}><ChevronLeft aria-hidden="true" size={16} strokeWidth={1.5} />Newer</Button>
              <Button variant="secondary" className="h-9" disabled={offset + PAGE_SIZE >= total} onClick={() => setOffset(offset + PAGE_SIZE)}>Older<ChevronRight aria-hidden="true" size={16} strokeWidth={1.5} /></Button>
            </div>
          </div>
        </section>
      ) : null}
    </div>
  )
}
