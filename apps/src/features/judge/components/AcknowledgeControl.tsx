import { UserCheck } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { Button } from '../../../shared/ui/Button'
import { acknowledge } from '../JudgeApi'

/** Take ownership of a verdict, with an optional note. Shared by Overview and the Judge page. */
/** `verdict` is any verdict of the incident: acknowledging one owns the incident. */
export function AcknowledgeControl({ verdict, run }: { verdict: { id: string }; run: (action: () => Promise<unknown>) => Promise<void> }) {
  const [open, setOpen] = useState(false)
  const [note, setNote] = useState('')
  const [pending, setPending] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setPending(true)
    await run(() => acknowledge(verdict.id, note))
    setPending(false)
  }

  if (!open) {
    return <Button variant="secondary" onClick={() => setOpen(true)}><UserCheck aria-hidden="true" size={16} strokeWidth={1.5} />Acknowledge</Button>
  }
  return (
    <form className="flex flex-col gap-2 sm:flex-row sm:items-center" onSubmit={submit}>
      <label className="sr-only" htmlFor={`note-${verdict.id}`}>Note (optional)</label>
      <input id={`note-${verdict.id}`} autoFocus className="input" maxLength={500} placeholder="Note (optional)" value={note} onChange={(event) => setNote(event.target.value)} />
      <div className="flex gap-2">
        <Button type="submit" disabled={pending}>Confirm</Button>
        <Button type="button" variant="ghost" onClick={() => setOpen(false)}>Cancel</Button>
      </div>
    </form>
  )
}
