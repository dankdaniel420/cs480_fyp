import { RotateCcw } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { ApiError } from '../../../shared/lib/Api'
import { Button } from '../../../shared/ui/Button'
import { reopenIncident } from '../JudgeApi'
import { blockingIncidentId } from '../Reopen'

type Props = {
  incidentId: string
  onReopened: () => void
  /** `blockedBy`: the host's newer open incident, when that is why it was refused. */
  onFailed: (message: string, blockedBy: string | null) => void
}

/** Take a resolved incident back to open. Inline like Resolve: a button, then a reason (required) and Reopen / Cancel. */
export function ReopenControl({ incidentId, onReopened, onFailed }: Props) {
  const [asking, setAsking] = useState(false)
  const [reason, setReason] = useState('')
  const [pending, setPending] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setPending(true)
    try {
      await reopenIncident(incidentId, reason)
      setAsking(false)
      setReason('')
      onReopened()
    } catch (cause) {
      setAsking(false)
      onFailed(cause instanceof Error ? cause.message : 'Could not reopen the incident', cause instanceof ApiError ? blockingIncidentId(cause.body) : null)
    }
    setPending(false)
  }

  if (!asking) {
    return (
      <Button variant="secondary" onClick={() => setAsking(true)}>
        <RotateCcw aria-hidden="true" size={16} strokeWidth={1.5} />
        Reopen
      </Button>
    )
  }
  return (
    <form role="alertdialog" aria-label="Confirm reopen" className="flex flex-wrap items-center gap-2" onSubmit={submit}>
      <label className="sr-only" htmlFor="reopen-reason">Why reopen it?</label>
      <input id="reopen-reason" autoFocus required className="input w-72 max-w-full" maxLength={500} placeholder="Why reopen it?" value={reason} onChange={(event) => setReason(event.target.value)} />
      <Button type="submit" disabled={pending || reason.trim() === ''}>Reopen</Button>
      <Button type="button" variant="ghost" onClick={() => setAsking(false)}>Cancel</Button>
    </form>
  )
}
