import { BellOff } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { useFormatTime } from '../../../shared/lib/UseFormatTime'
import { Button } from '../../../shared/ui/Button'
import { Select } from '../../../shared/ui/Select'
import { ErrorState } from '../../../shared/ui/States'
import { useCan } from '../../auth/AuthStore'
import { endSnooze, type Snooze, snoozeHost } from '../JudgeApi'

const durations = [
  { value: '1', label: '1 hour' },
  { value: '4', label: '4 hours' },
  { value: '24', label: '24 hours' },
]

type Props = { incidentId: string; snooze: Snooze | null | undefined; onChanged: () => void; resolved?: boolean }

/** Quieten the incident's host: who set it and why stay on screen, and a confirmed alert still ends it. */
export function SnoozeControl({ incidentId, snooze, onChanged, resolved = false }: Props) {
  const canAct = useCan('alerts:acknowledge') && !resolved
  const formatTime = useFormatTime()
  const [asking, setAsking] = useState(false)
  const [hours, setHours] = useState('4')
  const [reason, setReason] = useState('')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function run(action: () => Promise<unknown>) {
    setPending(true)
    setError(null)
    try {
      await action()
      setAsking(false)
      setReason('')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not change the snooze')
    }
    setPending(false)
    onChanged()
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void run(() => snoozeHost(incidentId, Number(hours), reason))
  }

  return (
    <div className="space-y-2 border-t border-rule pt-4">
      {snooze ? (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="min-w-0 break-words text-sm text-ink">
            <BellOff aria-hidden="true" size={16} className="mr-1.5 inline align-[-2px]" strokeWidth={1.5} />
            <span className="font-semibold">Host snoozed until {formatTime(snooze.until)}</span>
            <span className="text-ink-muted"> · alert time · by {snooze.by_name} — {snooze.reason}</span>
          </p>
          {canAct ? <Button variant="ghost" size="sm" disabled={pending} onClick={() => void run(() => endSnooze(incidentId))}>End snooze</Button> : null}
        </div>
      ) : canAct && !asking ? (
        <Button variant="ghost" size="sm" onClick={() => setAsking(true)}>
          <BellOff aria-hidden="true" size={16} strokeWidth={1.5} />
          Snooze host
        </Button>
      ) : null}

      {!snooze && canAct && asking ? (
        <form className="space-y-3" onSubmit={submit}>
          <div className="w-40">
            <p className="eyebrow mb-1">For</p>
            <Select label="For" value={hours} options={durations} onChange={setHours} />
          </div>
          <div>
            <label className="eyebrow mb-1 block" htmlFor={`snooze-reason-${incidentId}`}>Reason</label>
            <input id={`snooze-reason-${incidentId}`} autoFocus required className="input w-full" maxLength={500} value={reason} onChange={(event) => setReason(event.target.value)} />
          </div>
          <div className="flex gap-2">
            <Button type="submit" disabled={pending || reason.trim() === ''}>Confirm</Button>
            <Button type="button" variant="ghost" onClick={() => setAsking(false)}>Cancel</Button>
          </div>
        </form>
      ) : null}
      {!snooze && canAct && !asking ? <p className="text-xs text-ink-muted">A snoozed host notifies nobody about inconclusive alerts. A confirmed alert always ends the snooze.</p> : null}
      {error ? <ErrorState message={error} /> : null}
    </div>
  )
}
