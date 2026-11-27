import { Clock3, UserCheck } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useFormatTime } from '../../../shared/lib/UseFormatTime'
import { useNow } from '../../../shared/lib/UseNow'
import { Button } from '../../../shared/ui/Button'
import { StatusBadge } from '../../../shared/ui/StatusBadge'
import { ErrorState } from '../../../shared/ui/States'
import { useCan } from '../../auth/AuthStore'
import { type Incident, unacknowledge } from '../../judge/JudgeApi'
import { SimulatedBadge } from '../../judge/components/SimulatedBadge'
import { AcknowledgeControl } from '../../judge/components/AcknowledgeControl'
import { isSnoozed } from '../../judge/Snooze'

const severity = { confirmed: 'Confirmed', inconclusive: 'Inconclusive' } as const

function AlertSummary({ incident, now }: { incident: Incident; now: number }) {
  const critical = incident.severity === 'confirmed'
  const formatTime = useFormatTime()
  return (
    <div className="flex items-start gap-3">
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <Link className="font-semibold text-ink hover:underline" to={`/judge/incidents/${incident.id}`}>{incident.host}</Link>
          <span className="flex items-center gap-3">
            <SimulatedBadge simulated={incident.simulated} />
            {isSnoozed(incident, now) ? <StatusBadge tone="neutral">Snoozed</StatusBadge> : null}
            <StatusBadge tone={critical ? 'critical' : 'warning'}>{severity[incident.severity]}</StatusBadge>
          </span>
        </div>
        <p className="mt-1 text-sm text-ink-muted">
          Flagged {incident.flag_count}× by <span className="capitalize">{incident.sources.join(', ')}</span> · peak {incident.peak_score.toFixed(2)}
        </p>
        <p className="mt-2 flex items-center gap-1.5 text-xs text-ink-muted"><Clock3 aria-hidden="true" size={13} strokeWidth={1.5} />Last flagged {formatTime(incident.last_flag_at)}</p>
      </div>
    </div>
  )
}

/** The open incidents: one entry per host however often it's flagged, owned with one acknowledgement. */
export function ActiveAlertsPanel({ incidents, onChanged }: { incidents: Incident[]; onChanged: () => void }) {
  const canAcknowledge = useCan('alerts:acknowledge')
  const formatTime = useFormatTime()
  const [error, setError] = useState<string | null>(null)
  // Open until a person acknowledges it: the judge never dismisses one itself.
  // All of them, confirmed first, in a box that scrolls: a burst of newer
  // inconclusive incidents can't push a real alert out of sight.
  // A snoozed host is still listed (with its badge) but not counted as unowned.
  const now = useNow()
  const unowned = incidents.filter((incident) => !incident.acknowledgement && !isSnoozed(incident, now))
  const open = [...unowned.filter((incident) => incident.severity === 'confirmed'), ...unowned.filter((incident) => incident.severity !== 'confirmed')]
  // Owned incidents stay in the list, after the unowned ones: acknowledging is not dismissing.
  const all = [...open, ...incidents.filter((incident) => !open.includes(incident))]

  // Refresh either way: after a 409 the panel should show who got there first.
  async function run(action: () => Promise<unknown>) {
    setError(null)
    try {
      await action()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not update the alert')
    }
    onChanged()
  }

  return (
    <section aria-label="Active alerts" className="scroll-mt-24" id="active-alerts">
      <div className="flex items-start justify-between gap-4">
        <div>
          <p className="eyebrow">Live incidents</p>
          <h2 className="mt-1 text-xl font-semibold text-ink">
            Active alerts{open.length > 0 ? <span className={`ml-2 text-sm font-semibold ${open.some((incident) => incident.severity === 'confirmed') ? 'text-critical' : 'text-ink-muted'}`}>{open.length} unowned</span> : null}
          </h2>
        </div>
        <div className="flex items-center gap-2">
          {!canAcknowledge ? (
            <StatusBadge tone="neutral">Read-only</StatusBadge>
          ) : null}
        </div>
      </div>

      {error ? <ErrorState message={error} /> : null}

      {all.length === 0 ? (
        <p className="mt-6 text-sm text-ink-muted">No open incidents. Alerts appear here once the judge flags a host.</p>
      ) : (
        <div className="mt-6 max-h-[28rem] divide-y divide-rule overflow-y-auto overscroll-contain pr-2" tabIndex={0} aria-label={`${all.length} open alerts, ${open.length} unowned`}>
          {all.map((incident) => (
            <article className="space-y-3 py-4 first:pt-0 last:pb-0" key={incident.id}>
              <AlertSummary incident={incident} now={now} />
              {incident.acknowledgement ? (
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="flex items-center gap-1.5 text-xs text-ink-muted">
                    <UserCheck aria-hidden="true" size={13} strokeWidth={1.5} />
                    <span><span className="font-semibold text-ink">{incident.acknowledgement.by_name}</span> is on it · {formatTime(incident.acknowledgement.at, 'time')}{incident.acknowledgement.note ? ` — ${incident.acknowledgement.note}` : ''}</span>
                  </p>
                  {canAcknowledge ? (
                    <Button variant="ghost" size="sm" onClick={() => void run(() => unacknowledge(incident.lead_verdict_id))}>Un-acknowledge</Button>
                  ) : null}
                </div>
              ) : canAcknowledge ? (
                <div className="flex justify-end"><AcknowledgeControl verdict={{ id: incident.lead_verdict_id }} run={run} /></div>
              ) : null}
            </article>
          ))}
        </div>
      )}

    </section>
  )
}
