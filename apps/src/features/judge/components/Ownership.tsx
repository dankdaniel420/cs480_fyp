import { UserCheck } from 'lucide-react'
import { useState } from 'react'
import { useFormatTime } from '../../../shared/lib/UseFormatTime'
import { Button } from '../../../shared/ui/Button'
import { ErrorState } from '../../../shared/ui/States'
import { useCan } from '../../auth/AuthStore'
import { type Acknowledgement, unacknowledge } from '../JudgeApi'
import { AcknowledgeControl } from './AcknowledgeControl'
import { ReassignControl } from './ReassignControl'

/** Who owns the alert, or the control to take it: where a notification lands, not only on Overview. */
type Props = {
  /** Any verdict of the incident: acknowledging it owns the whole incident. */
  verdictId: string
  acknowledgement: Acknowledgement | null
  onChanged: () => void
  /** A resolved incident: who owned it is history, so no controls. */
  resolved?: boolean
  /** Set for an incident: it can be handed to someone else. A lone verdict from before incidents cannot. */
  incidentId?: string
}

export function Ownership({ verdictId, acknowledgement, onChanged, resolved = false, incidentId }: Props) {
  const canAcknowledge = useCan('alerts:acknowledge') && !resolved
  const formatTime = useFormatTime()
  const [error, setError] = useState<string | null>(null)
  const ack = acknowledgement

  // Refresh either way: after a 409 the card should show who got there first.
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
    <div className="space-y-2">
      {ack ? (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="font-semibold text-ink">
            <UserCheck aria-hidden="true" size={16} className="mr-1.5 inline align-[-2px]" strokeWidth={1.5} />
            Acknowledged by {ack.by_name} · {formatTime(ack.at)}
            {ack.note ? <span className="font-normal text-ink-muted"> — {ack.note}</span> : null}
          </p>
          {canAcknowledge ? (
            <div className="flex flex-wrap gap-2">
              {incidentId ? <ReassignControl incidentId={incidentId} run={run} /> : null}
              <Button variant="ghost" size="sm" onClick={() => void run(() => unacknowledge(verdictId))}>Un-acknowledge</Button>
            </div>
          ) : null}
        </div>
      ) : canAcknowledge ? (
        <div className="space-y-2">
          <AcknowledgeControl verdict={{ id: verdictId }} run={run} />
          {incidentId ? <ReassignControl incidentId={incidentId} run={run} /> : null}
        </div>
      ) : (
        <p className="text-xs text-ink-muted">{resolved ? 'Nobody acknowledged it before it was resolved.' : 'Nobody has acknowledged this alert yet.'}</p>
      )}
      {error ? <ErrorState message={error} /> : null}
    </div>
  )
}
