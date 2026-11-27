import { UserRoundPlus } from 'lucide-react'
import { type FormEvent, useEffect, useState } from 'react'
import { Button } from '../../../shared/ui/Button'
import { Select } from '../../../shared/ui/Select'
import { useAuthStore } from '../../auth/AuthStore'
import { assignIncident, fetchAssignees } from '../JudgeApi'
import { type AssigneeOption, assigneeOptions, canConfirm, defaultAssignee } from '../Reassign'

/** Hand an open incident to a named colleague, or take it over. The caller hides it on a resolved incident and for a viewer. */
export function ReassignControl({ incidentId, run }: { incidentId: string; run: (action: () => Promise<unknown>) => Promise<void> }) {
  const meId = useAuthStore((state) => state.user?.id ?? '')
  const [open, setOpen] = useState(false)
  const [options, setOptions] = useState<AssigneeOption[]>([])
  const [loadError, setLoadError] = useState<string | null>(null)
  const [picked, setPicked] = useState('')
  const assignee = picked || defaultAssignee(options, meId)
  const [reason, setReason] = useState('')
  const [pending, setPending] = useState(false)

  useEffect(() => {
    if (!open) return
    let current = true
    fetchAssignees()
      .then((people) => {
        if (!current) return
        setOptions(assigneeOptions(people, meId))
      })
      .catch((cause) => {
        if (current) setLoadError(cause instanceof Error ? cause.message : 'Could not load who can take it')
      })
    return () => {
      current = false
    }
  }, [open, meId])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setPending(true)
    await run(() => assignIncident(incidentId, assignee, reason))
    setPending(false)
    setOpen(false)
    setReason('')
  }

  if (!open) {
    return <Button variant="ghost" size="sm" onClick={() => setOpen(true)}><UserRoundPlus aria-hidden="true" size={16} strokeWidth={1.5} />Reassign</Button>
  }
  return (
    <form className="flex w-full flex-col gap-2" onSubmit={submit} aria-label="Reassign">
      {/* Mounted once the options are in: Radix Select drops a value it has no item for yet. */}
      <div>
        {options.length === 0 ? (
          <p className="flex h-10 items-center text-xs text-ink-muted">{loadError ?? 'Loading who can take it…'}</p>
        ) : (
          <Select id={`assign-${incidentId}`} label="Assign to" value={assignee} options={options} onChange={setPicked} />
        )}
      </div>
      <label className="sr-only" htmlFor={`reason-${incidentId}`}>Reason</label>
      <input
        id={`reason-${incidentId}`}
        className="input"
        maxLength={500}
        placeholder={assignee === meId ? 'Reason (optional)' : 'Reason'}
        value={reason}
        onChange={(event) => setReason(event.target.value)}
      />
      <div className="flex gap-2">
        <Button type="submit" disabled={!canConfirm(assignee, meId, reason, pending)}>Confirm</Button>
        <Button type="button" variant="ghost" onClick={() => setOpen(false)}>Cancel</Button>
      </div>
    </form>
  )
}
