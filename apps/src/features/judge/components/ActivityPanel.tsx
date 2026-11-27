import { type FormEvent, useCallback, useState } from 'react'
import { useFormatTime } from '../../../shared/lib/UseFormatTime'
import { usePolledData } from '../../../shared/lib/UsePolledData'
import { Button } from '../../../shared/ui/Button'
import { ErrorState, LoadingState } from '../../../shared/ui/States'
import { useCan } from '../../auth/AuthStore'
import { fetchRating } from '../../rca/RcaApi'
import { describe, newestFirst } from '../Activity'
import { addComment, fetchActivity } from '../JudgeApi'
import { Panel } from './DetailLayout'

const SHOWN = 20
// Quick enough that an action on this page shows within the 10 seconds the spec asks for.
const ACTIVITY_POLL_MS = 10_000

/** What happened to the incident, newest first: the judge's record plus the root-cause rating, which lives in the RCA service. */
export function ActivityPanel({ incidentId, rcaId, refreshKey }: { incidentId: string; rcaId: string | null; refreshKey: string }) {
  const formatTime = useFormatTime()
  const canComment = useCan('alerts:acknowledge')
  const [all, setAll] = useState(false)
  const [text, setText] = useState('')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const activity = usePolledData(
    useCallback(async () => {
      const entries = await fetchActivity(incidentId)
      // The rating is one extra row: if the RCA service is down the rest still shows.
      const rating = rcaId ? await fetchRating(rcaId).then((reply) => reply.rating).catch(() => null) : null
      return newestFirst(entries, rating)
    }, [incidentId, rcaId]),
    ACTIVITY_POLL_MS,
    `${incidentId}|${rcaId}|${refreshKey}`,
  )

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setPending(true)
    setError(null)
    try {
      await addComment(incidentId, text)
      setText('')
      await activity.reload()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not add the comment')
    }
    setPending(false)
  }

  const rows = activity.data ?? []
  const visible = all ? rows : rows.slice(0, SHOWN)

  return (
    <Panel eyebrow="Record" title="Activity">
      <p className="text-xs text-ink-muted">Newest first. Times are alert time.</p>
      {canComment ? (
        <form className="mt-4 space-y-2" onSubmit={submit}>
          <label className="eyebrow block" htmlFor={`comment-${incidentId}`}>Add a comment</label>
          <textarea id={`comment-${incidentId}`} className="input h-auto min-h-24 cursor-text py-2" maxLength={1000} value={text} onChange={(event) => setText(event.target.value)} />
          <Button type="submit" variant="secondary" disabled={pending || text.trim() === ''}>Add comment</Button>
          {error ? <ErrorState message={error} /> : null}
        </form>
      ) : null}
      {activity.data === null ? (
        <div className="mt-2">
          {activity.error ? <ErrorState message={activity.error} onRetry={() => void activity.reload()} /> : <LoadingState label="Loading the activity…" slowHint="The judge service is slow to respond." />}
        </div>
      ) : (
        <>
          <ol className="mt-2">
            {visible.map((entry) => {
              const { actor, text } = describe(entry, formatTime)
              return (
                <li key={entry.id} className="border-b border-rule py-2">
                  <div className="flex flex-wrap items-baseline justify-between gap-x-3">
                    <p className="wrap-anywhere text-sm text-ink">
                      {actor ? <span className="font-semibold">{actor} </span> : null}
                      {text}
                    </p>
                    <time className="whitespace-nowrap text-xs tabular-nums text-ink-muted" dateTime={entry.at}>{formatTime(entry.at)}</time>
                  </div>
                  {entry.note ? <p className="mt-1 wrap-anywhere text-sm text-ink-muted">{entry.note}</p> : null}
                </li>
              )
            })}
          </ol>
          {rows.length > SHOWN && !all ? (
            <Button className="mt-2" variant="ghost" size="sm" onClick={() => setAll(true)}>Show all {rows.length}</Button>
          ) : null}
        </>
      )}
    </Panel>
  )
}
